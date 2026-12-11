"""
Pengambil data historis saham IDX (BEI) via Yahoo Finance Chart API (.JK)
dengan cache memori (TTL 5 menit) dan fallback simulasi realistis jika offline.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import requests

IDX_PRESETS: List[Dict[str, Any]] = [
    {"ticker": "BBCA", "name": "Bank Central Asia Tbk", "sector": "Perbankan", "base_price": 9850},
    {"ticker": "BBRI", "name": "Bank Rakyat Indonesia Tbk", "sector": "Perbankan", "base_price": 4650},
    {"ticker": "BMRI", "name": "Bank Mandiri (Persero) Tbk", "sector": "Perbankan", "base_price": 6250},
    {"ticker": "BBNI", "name": "Bank Negara Indonesia Tbk", "sector": "Perbankan", "base_price": 5100},
    {"ticker": "TLKM", "name": "Telkom Indonesia (Persero) Tbk", "sector": "Telekomunikasi", "base_price": 2950},
    {"ticker": "ASII", "name": "Astra International Tbk", "sector": "Otomotif & Konglomerasi", "base_price": 5050},
    {"ticker": "UNVR", "name": "Unilever Indonesia Tbk", "sector": "Konsumer", "base_price": 2250},
    {"ticker": "ICBP", "name": "Indofood CBP Sukses Makmur Tbk", "sector": "Konsumer", "base_price": 11400},
    {"ticker": "INDF", "name": "Indofood Sukses Makmur Tbk", "sector": "Konsumer", "base_price": 7300},
    {"ticker": "KLBF", "name": "Kalbe Farma Tbk", "sector": "Kesehatan", "base_price": 1520},
    {"ticker": "GOTO", "name": "GoTo Gojek Tokopedia Tbk", "sector": "Teknologi", "base_price": 74},
    {"ticker": "ANTM", "name": "Aneka Tambang Tbk", "sector": "Tambang & Mineral", "base_price": 1560},
    {"ticker": "MDKA", "name": "Merdeka Copper Gold Tbk", "sector": "Tambang & Mineral", "base_price": 2380},
    {"ticker": "AMMN", "name": "Amman Mineral Internasional Tbk", "sector": "Tambang & Mineral", "base_price": 9100},
    {"ticker": "ADRO", "name": "Alamtri Resources Indonesia Tbk", "sector": "Energi", "base_price": 2650},
    {"ticker": "PTBA", "name": "Bukit Asam Tbk", "sector": "Energi", "base_price": 2840},
    {"ticker": "PGAS", "name": "Perusahaan Gas Negara Tbk", "sector": "Energi", "base_price": 1540},
    {"ticker": "BREN", "name": "Barito Renewables Energy Tbk", "sector": "Energi Terbarukan", "base_price": 7650},
    {"ticker": "SMGR", "name": "Semen Indonesia (Persero) Tbk", "sector": "Material Dasar", "base_price": 3850},
    {"ticker": "CPIN", "name": "Charoen Pokphand Indonesia Tbk", "sector": "Konsumer", "base_price": 4980},
]

PRESET_MAP: Dict[str, Dict[str, Any]] = {item["ticker"]: item for item in IDX_PRESETS}

RANGE_TO_DAYS: Dict[str, int] = {
    "3mo": 95,
    "6mo": 185,
    "1y": 370,
    "2y": 730,
}

_CACHE_LOCK = threading.Lock()
_CACHE: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}
CACHE_TTL_SECONDS = 300  # 5 menit

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def normalize_idx_ticker(raw: str) -> Tuple[str, str]:
    """Mengembalikan (kode_bersih, yahoo_symbol). Contoh: 'bbca' -> ('BBCA', 'BBCA.JK')."""
    cleaned = "".join(ch for ch in raw.strip().upper() if ch.isalnum() or ch in (".", "-", "^"))
    if not cleaned:
        cleaned = "BBCA"
    if cleaned.startswith("^"):
        return cleaned, cleaned
    if cleaned.endswith(".JK"):
        return cleaned[:-3], cleaned
    return cleaned, f"{cleaned}.JK"


def _round_idx_tick(price: float) -> float:
    """Membulatkan harga sesuai fraksi harga BEI (tick size IDX)."""
    if price < 200:
        tick = 1
    elif price < 500:
        tick = 2
    elif price < 2000:
        tick = 5
    elif price < 5000:
        tick = 10
    else:
        tick = 25
    return float(max(tick, round(price / tick) * tick))


def _generate_simulated_candles(clean_ticker: str, range_key: str) -> Dict[str, Any]:
    """
    Generator data OHLCV realistis (deterministik per kode saham)
    sebagai fallback otomatis ketika tidak ada koneksi internet / Yahoo Finance diblokir.
    """
    preset = PRESET_MAP.get(clean_ticker)
    base_price = float(preset["base_price"]) if preset else 2500.0
    name = preset["name"] if preset else f"PT {clean_ticker} Tbk"
    sector = preset["sector"] if preset else "IDX Umum"

    days_total = RANGE_TO_DAYS.get(range_key, 185)
    seed_bytes = hashlib.sha256(f"{clean_ticker}-idx-sim".encode("utf-8")).digest()
    seed_int = int.from_bytes(seed_bytes[:4], "big")

    # LCG sederhana deterministik
    state = seed_int

    def rand_unit() -> float:
        nonlocal state
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        return state / 0x7FFFFFFF

    def rand_norm() -> float:
        u1 = max(1e-7, rand_unit())
        u2 = rand_unit()
        return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)

    # Buat tanggal hari kerja (Senin-Jumat)
    today = dt.date.today()
    dates: List[dt.date] = []
    cur = today - dt.timedelta(days=days_total)
    while cur <= today:
        if cur.weekday() < 5:
            dates.append(cur)
        cur += dt.timedelta(days=1)

    # Karakteristik tren dan volatilitas unik per saham
    drift = (rand_unit() - 0.46) * 0.0012
    vol = 0.013 + rand_unit() * 0.015
    cycle_freq = 0.035 + rand_unit() * 0.04
    cycle_phase = rand_unit() * math.pi * 2.0

    price = base_price * (0.88 + rand_unit() * 0.24)
    candles: List[Dict[str, Any]] = []
    avg_vol = int(12_000_000 + rand_unit() * 65_000_000)

    for idx, d in enumerate(dates):
        cycle = math.sin(idx * cycle_freq + cycle_phase) * vol * 0.35
        mean_rev = math.log(base_price / max(50.0, price)) * 0.015
        ret = drift + cycle + mean_rev + rand_norm() * vol
        open_p = _round_idx_tick(price * (1.0 + rand_norm() * vol * 0.25))
        close_p = _round_idx_tick(max(50.0, price * math.exp(ret)))
        high_extra = abs(rand_norm()) * vol * 0.65
        low_extra = abs(rand_norm()) * vol * 0.65
        high_p = _round_idx_tick(max(open_p, close_p) * (1.0 + high_extra))
        low_p = _round_idx_tick(max(50.0, min(open_p, close_p) * (1.0 - low_extra)))

        vol_mult = 0.65 + abs(ret) / vol * 0.8 + rand_unit() * 0.5
        volume = int(avg_vol * vol_mult)

        candles.append({
            "time": d.isoformat(),
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "volume": volume,
        })
        price = close_p

    return {
        "ticker": clean_ticker,
        "yahoo_symbol": f"{clean_ticker}.JK",
        "name": name,
        "sector": sector,
        "currency": "IDR",
        "exchange": "IDX",
        "source": "simulated",
        "candles": candles,
    }


def fetch_idx_candles(raw_ticker: str, range_key: str = "1y") -> Dict[str, Any]:
    """
    Mengambil data historis OHLCV harian saham IDX dari Yahoo Finance.
    Jika gagal (offline/timeout/error), otomatis memakai fallback simulasi.
    """
    clean_ticker, yahoo_symbol = normalize_idx_ticker(raw_ticker)
    if range_key not in RANGE_TO_DAYS:
        range_key = "1y"

    cache_key = (yahoo_symbol, range_key)
    now = time.time()
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
            return cached[1]

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}"
    params = {
        "range": range_key,
        "interval": "1d",
        "includePrePost": "false",
        "events": "div,splits",
    }

    try:
        resp = requests.get(url, params=params, headers=_HEADERS, timeout=6)
        resp.raise_for_status()
        payload = resp.json()
        chart = payload.get("chart", {})
        results = chart.get("result")
        if not results:
            raise ValueError("Data saham tidak ditemukan di Yahoo Finance.")

        item = results[0]
        meta = item.get("meta", {})
        timestamps = item.get("timestamp") or []
        quote_list = (item.get("indicators", {}).get("quote") or [{}])
        quote = quote_list[0]

        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []

        candles: List[Dict[str, Any]] = []
        seen_dates = set()
        for i, ts in enumerate(timestamps):
            if i >= len(closes):
                break
            o = opens[i] if i < len(opens) else None
            h = highs[i] if i < len(highs) else None
            l = lows[i] if i < len(lows) else None
            c = closes[i] if i < len(closes) else None
            v = volumes[i] if i < len(volumes) else 0
            if None in (o, h, l, c) or c <= 0:
                continue
            date_str = dt.datetime.fromtimestamp(ts, tz=dt.timezone(dt.timedelta(hours=7))).strftime("%Y-%m-%d")
            if date_str in seen_dates:
                continue
            seen_dates.add(date_str)
            candles.append({
                "time": date_str,
                "open": round(float(o), 2),
                "high": round(float(h), 2),
                "low": round(float(l), 2),
                "close": round(float(c), 2),
                "volume": int(v or 0),
            })

        if len(candles) < 15:
            raise ValueError("Jumlah candle valid kurang dari 15 hari.")

        preset = PRESET_MAP.get(clean_ticker)
        result = {
            "ticker": clean_ticker,
            "yahoo_symbol": yahoo_symbol,
            "name": (preset["name"] if preset else meta.get("longName") or meta.get("shortName") or clean_ticker),
            "sector": (preset["sector"] if preset else "IDX"),
            "currency": meta.get("currency") or "IDR",
            "exchange": meta.get("exchangeName") or "IDX",
            "source": "yahoo_finance",
            "candles": candles,
        }

        with _CACHE_LOCK:
            _CACHE[cache_key] = (now, result)
        return result

    except Exception:
        sim = _generate_simulated_candles(clean_ticker, range_key)
        with _CACHE_LOCK:
            _CACHE[cache_key] = (now, sim)
        return sim
