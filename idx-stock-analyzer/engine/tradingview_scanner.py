"""
Klien TradingView Scanner untuk pasar saham Indonesia (IDX).
Mengambil harga terbaru, volume, indikator teknikal, rekomendasi resmi TradingView
(Recommend.All / MA / Oscillators), serta metrik fundamental (PER, PBV, Market Cap)
dalam 1 kali permintaan HTTP tanpa login.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional
import requests

TV_SCAN_URL = "https://scanner.tradingview.com/indonesia/scan"

TV_COLUMNS = [
    "name",                     # 0
    "description",              # 1
    "sector",                   # 2
    "close",                    # 3
    "change",                   # 4  (%)
    "change_abs",               # 5  (Rp)
    "volume",                   # 6
    "relative_volume_10d_calc", # 7
    "RSI",                      # 8
    "MACD.macd",                # 9
    "MACD.signal",              # 10
    "EMA20",                    # 11
    "SMA50",                    # 12
    "SMA200",                   # 13
    "Recommend.All",            # 14 (-1..+1)
    "Recommend.MA",             # 15 (-1..+1)
    "Recommend.Other",          # 16 (-1..+1)
    "price_earnings_ttm",       # 17 (PER)
    "price_book_fq",            # 18 (PBV)
    "market_cap_basic",         # 19 (Market Cap IDR)
    "ATR",                      # 20
]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Content-Type": "application/json",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}

_CACHE_LOCK = threading.Lock()
_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}
TV_CACHE_TTL = 120  # 2 menit


def tv_recommend_label(val: Optional[float]) -> str:
    if val is None:
        return "NEUTRAL"
    if val >= 0.5:
        return "STRONG BUY"
    if val >= 0.1:
        return "BUY"
    if val <= -0.5:
        return "STRONG SELL"
    if val <= -0.1:
        return "SELL"
    return "NEUTRAL"


def tv_recommend_id(label: str) -> str:
    mapping = {
        "STRONG BUY": "Sangat Bullish",
        "BUY": "Bullish",
        "NEUTRAL": "Netral",
        "SELL": "Bearish",
        "STRONG SELL": "Sangat Bearish",
    }
    return mapping.get(label, "Netral")


def _safe_float(v: Any, digits: int = 2) -> Optional[float]:
    if v is None:
        return None
    try:
        return round(float(v), digits)
    except (TypeError, ValueError):
        return None


def _parse_row(row: Dict[str, Any]) -> Dict[str, Any]:
    d = row.get("d") or []

    def col(idx: int) -> Any:
        return d[idx] if idx < len(d) else None

    symbol_full = str(row.get("s") or "")
    ticker = symbol_full.split(":")[-1] if ":" in symbol_full else str(col(0) or "")
    rec_all = _safe_float(col(14), 3)
    rec_ma = _safe_float(col(15), 3)
    rec_osc = _safe_float(col(16), 3)
    close_p = _safe_float(col(3), 2)
    ema20 = _safe_float(col(11), 2)
    sma50 = _safe_float(col(12), 2)
    macd_v = _safe_float(col(9), 2)
    macd_s = _safe_float(col(10), 2)
    macd_hist = round(macd_v - macd_s, 2) if (macd_v is not None and macd_s is not None) else None

    if close_p is not None and ema20 is not None and sma50 is not None:
        if close_p > ema20 > sma50:
            trend = "Uptrend"
        elif close_p < ema20 < sma50:
            trend = "Downtrend"
        else:
            trend = "Sideways / Transisi"
    else:
        trend = "Sideways"

    rec_label = tv_recommend_label(rec_all)
    score_100 = int(round((rec_all or 0.0) * 100))

    return {
        "ticker": ticker.upper(),
        "tv_symbol": symbol_full or f"IDX:{ticker.upper()}",
        "name": str(col(1) or ticker),
        "sector_tv": str(col(2) or ""),
        "close": close_p,
        "change_pct": _safe_float(col(4), 2),
        "change": _safe_float(col(5), 2),
        "volume": int(col(6) or 0),
        "rvol": _safe_float(col(7), 2),
        "rsi": _safe_float(col(8), 2),
        "macd": macd_v,
        "macd_signal": macd_s,
        "macd_hist": macd_hist,
        "ema20": ema20,
        "sma50": sma50,
        "sma200": _safe_float(col(13), 2),
        "recommend_all": rec_all,
        "recommend_label": rec_label,
        "recommend_id": tv_recommend_id(rec_label),
        "recommend_ma": rec_ma,
        "recommend_ma_label": tv_recommend_label(rec_ma),
        "recommend_osc": rec_osc,
        "recommend_osc_label": tv_recommend_label(rec_osc),
        "score": score_100,
        "trend": trend,
        "per": _safe_float(col(17), 2),
        "pbv": _safe_float(col(18), 2),
        "market_cap": _safe_float(col(19), 0),
        "atr": _safe_float(col(20), 2),
        "source": "tradingview",
    }


def fetch_tv_batch(tickers: List[str], timeout: float = 6.0) -> Dict[str, Dict[str, Any]]:
    """
    Mengambil data banyak saham IDX sekaligus dari TradingView Scanner.
    Mengembalikan dict {TICKER: parsed_data}. Jika gagal/offline, mengembalikan {}.
    """
    clean_tickers = [t.strip().upper().replace(".JK", "").replace("IDX:", "") for t in tickers if t.strip()]
    if not clean_tickers:
        return {}

    now = time.time()
    result: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []

    with _CACHE_LOCK:
        for t in clean_tickers:
            cached = _CACHE.get(t)
            if cached and (now - cached[0]) < TV_CACHE_TTL:
                result[t] = cached[1]
            else:
                missing.append(t)

    if not missing:
        return result

    payload = {
        "symbols": {
            "tickers": [f"IDX:{t}" for t in missing],
            "query": {"types": []},
        },
        "columns": TV_COLUMNS,
    }

    try:
        resp = requests.post(TV_SCAN_URL, json=payload, headers=_HEADERS, timeout=timeout)
        resp.raise_for_status()
        body = resp.json()
        rows = body.get("data") or []
        with _CACHE_LOCK:
            for row in rows:
                parsed = _parse_row(row)
                tk = parsed["ticker"]
                if tk:
                    _CACHE[tk] = (now, parsed)
                    result[tk] = parsed
    except Exception:
        pass

    return result


def fetch_tv_quote(ticker: str) -> Optional[Dict[str, Any]]:
    """Mengambil 1 saham IDX dari TradingView Scanner (atau None jika gagal)."""
    clean = ticker.strip().upper().replace(".JK", "").replace("IDX:", "")
    if clean.startswith("^"):
        return None
    batch = fetch_tv_batch([clean])
    return batch.get(clean)
