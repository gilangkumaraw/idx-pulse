"""
Pengambil data historis & intraday saham IDX (BEI) via Yahoo Finance Chart API (.JK)
dengan cache adaptif (25 detik untuk intraday, 5 menit untuk harian),
status jam bursa BEI (WIB), dan fallback simulasi realistis jika offline.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import requests
from requests.adapters import HTTPAdapter

WIB_TZ = dt.timezone(dt.timedelta(hours=7))

# Session HTTP dengan connection pooling (Keep-Alive) agar fetch ke Yahoo Finance 3-4x lebih cepat
_HTTP_SESSION = requests.Session()
_ADAPTER = HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=0)
_HTTP_SESSION.mount("https://", _ADAPTER)
_HTTP_SESSION.mount("http://", _ADAPTER)

_FALLBACK_PRESETS: List[Dict[str, Any]] = [
    {"ticker": "BBCA", "name": "Bank Central Asia Tbk", "sector": "Keuangan & Perbankan", "base_price": 9850},
    {"ticker": "BBRI", "name": "Bank Rakyat Indonesia Tbk", "sector": "Keuangan & Perbankan", "base_price": 4650},
    {"ticker": "BMRI", "name": "Bank Mandiri (Persero) Tbk", "sector": "Keuangan & Perbankan", "base_price": 6250},
    {"ticker": "BBNI", "name": "Bank Negara Indonesia Tbk", "sector": "Keuangan & Perbankan", "base_price": 5100},
    {"ticker": "TLKM", "name": "Telkom Indonesia (Persero) Tbk", "sector": "Telekomunikasi & Media", "base_price": 2950},
    {"ticker": "ASII", "name": "Astra International Tbk", "sector": "Manufaktur", "base_price": 5050},
    {"ticker": "UNVR", "name": "Unilever Indonesia Tbk", "sector": "Konsumer", "base_price": 2250},
    {"ticker": "ICBP", "name": "Indofood CBP Sukses Makmur Tbk", "sector": "Konsumer", "base_price": 11400},
    {"ticker": "INDF", "name": "Indofood Sukses Makmur Tbk", "sector": "Konsumer", "base_price": 7300},
    {"ticker": "KLBF", "name": "Kalbe Farma Tbk", "sector": "Kesehatan & Farmasi", "base_price": 1520},
    {"ticker": "GOTO", "name": "GoTo Gojek Tokopedia Tbk", "sector": "Teknologi", "base_price": 74},
    {"ticker": "ANTM", "name": "Aneka Tambang Tbk", "sector": "Tambang & Material", "base_price": 1560},
    {"ticker": "MDKA", "name": "Merdeka Copper Gold Tbk", "sector": "Tambang & Material", "base_price": 2380},
    {"ticker": "AMMN", "name": "Amman Mineral Internasional Tbk", "sector": "Tambang & Material", "base_price": 9100},
    {"ticker": "ADRO", "name": "Alamtri Resources Indonesia Tbk", "sector": "Energi & Batubara", "base_price": 2650},
    {"ticker": "PTBA", "name": "Bukit Asam Tbk", "sector": "Energi & Batubara", "base_price": 2840},
    {"ticker": "PGAS", "name": "Perusahaan Gas Negara Tbk", "sector": "Utilitas & Energi", "base_price": 1540},
    {"ticker": "BREN", "name": "Barito Renewables Energy Tbk", "sector": "Utilitas & Energi", "base_price": 7650},
    {"ticker": "SMGR", "name": "Semen Indonesia (Persero) Tbk", "sector": "Tambang & Material", "base_price": 3850},
    {"ticker": "CPIN", "name": "Charoen Pokphand Indonesia Tbk", "sector": "Konsumer", "base_price": 4980},
]


def _load_all_idx_stocks() -> List[Dict[str, Any]]:
    json_path = Path(__file__).resolve().parent / "idx_all_stocks.json"
    if json_path.exists():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
            if isinstance(data, list) and len(data) >= 20:
                return data
        except Exception:
            pass
    return list(_FALLBACK_PRESETS)


IDX_ALL_STOCKS: List[Dict[str, Any]] = _load_all_idx_stocks()
IDX_PRESETS: List[Dict[str, Any]] = IDX_ALL_STOCKS[:45]
PRESET_MAP: Dict[str, Dict[str, Any]] = {item["ticker"]: item for item in IDX_ALL_STOCKS}
PRESET_MAP["IHSG"] = {
    "ticker": "IHSG",
    "name": "Indeks Harga Saham Gabungan (BEI)",
    "sector": "Indeks Utama",
    "base_price": 7250,
}


def get_universe_stocks(universe: str = "top45", sector: str = "ALL") -> List[Dict[str, Any]]:
    """Mengembalikan daftar emiten berdasarkan cakupan (top45/top100/top200/all) dan sektor."""
    u = str(universe or "top45").strip().lower()
    if u == "all":
        pool = IDX_ALL_STOCKS
    elif u == "top200":
        pool = IDX_ALL_STOCKS[:200]
    elif u == "top100":
        pool = IDX_ALL_STOCKS[:100]
    else:
        pool = IDX_ALL_STOCKS[:45]

    if sector and sector.upper() != "ALL":
        sec_low = sector.strip().lower()
        pool = [p for p in pool if p["sector"].lower() == sec_low]
    return pool

# Konfigurasi tiap range: (yahoo_range, interval, is_intraday, cache_ttl_sec, sim_bars)
RANGE_CONFIG: Dict[str, Dict[str, Any]] = {
    "1d":  {"yf_range": "5d",  "interval": "5m",  "is_intraday": True,  "ttl": 25,  "sim_bars": 80,  "label": "Intraday 5m"},
    "5d":  {"yf_range": "5d",  "interval": "15m", "is_intraday": True,  "ttl": 30,  "sim_bars": 110, "label": "5 Hari (15m)"},
    "1mo": {"yf_range": "1mo", "interval": "1h",  "is_intraday": True,  "ttl": 60,  "sim_bars": 120, "label": "1 Bulan (1 Jam)"},
    "3mo": {"yf_range": "3mo", "interval": "1d",  "is_intraday": False, "ttl": 300, "sim_bars": 95,  "label": "3 Bulan (1D)"},
    "6mo": {"yf_range": "6mo", "interval": "1d",  "is_intraday": False, "ttl": 300, "sim_bars": 185, "label": "6 Bulan (1D)"},
    "1y":  {"yf_range": "1y",  "interval": "1d",  "is_intraday": False, "ttl": 300, "sim_bars": 370, "label": "1 Tahun (1D)"},
    "2y":  {"yf_range": "2y",  "interval": "1d",  "is_intraday": False, "ttl": 300, "sim_bars": 730, "label": "2 Tahun (1D)"},
}

_CACHE_LOCK = threading.Lock()
_CACHE: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}
MAX_CACHE_ENTRIES = 350


def _cache_put(key: Tuple[str, str], now: float, val: Dict[str, Any]) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= MAX_CACHE_ENTRIES and key not in _CACHE:
            # Hapus 50 entri tertua agar RAM tetap hemat di cloud free tier
            oldest = sorted(_CACHE.items(), key=lambda kv: kv[1][0])[:50]
            for k, _ in oldest:
                _CACHE.pop(k, None)
        _CACHE[key] = (now, val)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def get_idx_market_status() -> Dict[str, Any]:
    """Menentukan status jam bursa BEI (WIB / UTC+7)."""
    now = dt.datetime.now(WIB_TZ)
    wd = now.weekday()  # 0=Senin .. 6=Minggu
    hm = now.hour * 60 + now.minute
    time_str = now.strftime("%H:%M:%S WIB")

    if wd >= 5:
        return {"is_open": False, "session": "closed", "label": "Bursa Tutup (Akhir Pekan)", "wib_time": time_str}

    # Senin-Kamis: Sesi 1 09:00-12:00, Istirahat 12:00-13:30, Sesi 2 13:30-16:00
    # Jumat: Sesi 1 09:00-11:30, Istirahat 11:30-14:00, Sesi 2 14:00-16:00
    s1_start = 9 * 60
    s1_end = (11 * 60 + 30) if wd == 4 else (12 * 60)
    s2_start = (14 * 60) if wd == 4 else (13 * 60 + 30)
    s2_end = 16 * 60

    if s1_start <= hm < s1_end:
        return {"is_open": True, "session": "sesi_1", "label": "Bursa Buka • Sesi 1", "wib_time": time_str}
    if s1_end <= hm < s2_start:
        return {"is_open": False, "session": "break", "label": "Istirahat Siang BEI", "wib_time": time_str}
    if s2_start <= hm <= s2_end:
        return {"is_open": True, "session": "sesi_2", "label": "Bursa Buka • Sesi 2", "wib_time": time_str}
    return {"is_open": False, "session": "closed", "label": "Bursa Tutup", "wib_time": time_str}


def normalize_idx_ticker(raw: str) -> Tuple[str, str]:
    """Mengembalikan (kode_bersih, yahoo_symbol). Contoh: 'bbca' -> ('BBCA', 'BBCA.JK'), 'ihsg' -> ('IHSG', '^JKSE')."""
    cleaned = "".join(ch for ch in raw.strip().upper() if ch.isalnum() or ch in (".", "-", "^"))
    if not cleaned or cleaned in ("IHSG", "JKSE", "^JKSE", "COMPOSITE", "IDX:COMPOSITE"):
        return "IHSG", "^JKSE"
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
    Generator data OHLCV realistis (mendukung intraday & harian)
    sebagai fallback otomatis ketika tidak ada koneksi internet / Yahoo Finance diblokir.
    """
    cfg = RANGE_CONFIG.get(range_key, RANGE_CONFIG["1y"])
    is_intraday = cfg["is_intraday"]
    preset = PRESET_MAP.get(clean_ticker)
    base_price = float(preset["base_price"]) if preset else 2500.0
    name = preset["name"] if preset else f"PT {clean_ticker} Tbk"
    sector = preset["sector"] if preset else "IDX Umum"

    seed_bytes = hashlib.sha256(f"{clean_ticker}-{range_key}-idx-sim".encode("utf-8")).digest()
    state = int.from_bytes(seed_bytes[:4], "big")

    def rand_unit() -> float:
        nonlocal state
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        return state / 0x7FFFFFFF

    def rand_norm() -> float:
        u1 = max(1e-7, rand_unit())
        u2 = rand_unit()
        return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)

    drift = (rand_unit() - 0.46) * (0.0002 if is_intraday else 0.0012)
    vol = (0.0035 if is_intraday else 0.014) + rand_unit() * (0.003 if is_intraday else 0.012)
    cycle_freq = 0.08 if is_intraday else (0.035 + rand_unit() * 0.04)
    cycle_phase = rand_unit() * math.pi * 2.0

    price = base_price * (0.94 + rand_unit() * 0.12)
    avg_vol = int((1_200_000 if is_intraday else 15_000_000) + rand_unit() * (4_000_000 if is_intraday else 55_000_000))
    candles: List[Dict[str, Any]] = []

    if is_intraday:
        step_min = 5 if cfg["interval"] == "5m" else (15 if cfg["interval"] == "15m" else 60)
        n_bars = cfg["sim_bars"]
        now_wib = dt.datetime.now(WIB_TZ).replace(second=0, microsecond=0)
        start_ts = int((now_wib - dt.timedelta(minutes=step_min * n_bars)).timestamp()) + 7 * 3600
        for idx in range(n_bars):
            cycle = math.sin(idx * cycle_freq + cycle_phase) * vol * 0.35
            mean_rev = math.log(base_price / max(50.0, price)) * 0.02
            ret = drift + cycle + mean_rev + rand_norm() * vol
            open_p = _round_idx_tick(price * (1.0 + rand_norm() * vol * 0.25))
            close_p = _round_idx_tick(max(50.0, price * math.exp(ret)))
            high_p = _round_idx_tick(max(open_p, close_p) * (1.0 + abs(rand_norm()) * vol * 0.6))
            low_p = _round_idx_tick(max(50.0, min(open_p, close_p) * (1.0 - abs(rand_norm()) * vol * 0.6)))
            volume = int(avg_vol * (0.6 + abs(ret) / vol * 0.7 + rand_unit() * 0.5))
            candles.append({
                "time": start_ts + idx * step_min * 60,
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": close_p,
                "volume": volume,
            })
            price = close_p
    else:
        days_total = cfg["sim_bars"]
        today = dt.date.today()
        dates: List[dt.date] = []
        cur = today - dt.timedelta(days=days_total)
        while cur <= today:
            if cur.weekday() < 5:
                dates.append(cur)
            cur += dt.timedelta(days=1)

        for idx, d in enumerate(dates):
            cycle = math.sin(idx * cycle_freq + cycle_phase) * vol * 0.35
            mean_rev = math.log(base_price / max(50.0, price)) * 0.015
            ret = drift + cycle + mean_rev + rand_norm() * vol
            open_p = _round_idx_tick(price * (1.0 + rand_norm() * vol * 0.25))
            close_p = _round_idx_tick(max(50.0, price * math.exp(ret)))
            high_p = _round_idx_tick(max(open_p, close_p) * (1.0 + abs(rand_norm()) * vol * 0.65))
            low_p = _round_idx_tick(max(50.0, min(open_p, close_p) * (1.0 - abs(rand_norm()) * vol * 0.65)))
            volume = int(avg_vol * (0.65 + abs(ret) / vol * 0.8 + rand_unit() * 0.5))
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
        "interval": cfg["interval"],
        "is_intraday": is_intraday,
        "range_label": cfg["label"],
        "last_updated_wib": dt.datetime.now(WIB_TZ).strftime("%H:%M:%S WIB"),
        "live_quote": None,
        "source": "simulated",
        "candles": candles,
    }


def fetch_idx_candles(raw_ticker: str, range_key: str = "1y", force_refresh: bool = False) -> Dict[str, Any]:
    """
    Mengambil data OHLCV (intraday 5m/15m/1h maupun harian 1d) saham IDX dari Yahoo Finance.
    Jika gagal (offline/timeout/error), otomatis memakai fallback simulasi.
    """
    clean_ticker, yahoo_symbol = normalize_idx_ticker(raw_ticker)
    if range_key not in RANGE_CONFIG:
        range_key = "1y"

    cfg = RANGE_CONFIG[range_key]
    ttl = cfg["ttl"]
    is_intraday = cfg["is_intraday"]
    cache_key = (yahoo_symbol, range_key)
    now = time.time()

    if not force_refresh:
        with _CACHE_LOCK:
            cached = _CACHE.get(cache_key)
            if cached and (now - cached[0]) < ttl:
                return cached[1]

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}"
    params = {
        "range": cfg["yf_range"],
        "interval": cfg["interval"],
        "includePrePost": "false",
        "events": "div,splits",
    }

    try:
        resp = _HTTP_SESSION.get(url, params=params, headers=_HEADERS, timeout=4.0)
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
        seen_keys = set()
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

            if is_intraday:
                # Geser +7 jam agar sumbu waktu LightweightCharts tampil dalam WIB
                time_val: Any = int(ts) + 7 * 3600
            else:
                time_val = dt.datetime.fromtimestamp(ts, tz=WIB_TZ).strftime("%Y-%m-%d")

            if time_val in seen_keys:
                continue
            seen_keys.add(time_val)
            candles.append({
                "time": time_val,
                "open": round(float(o), 2),
                "high": round(float(h), 2),
                "low": round(float(l), 2),
                "close": round(float(c), 2),
                "volume": int(v or 0),
            })

        # Untuk mode 1d (5m), ambil maksimal 120 bar terakhir agar fokus ke sesi terbaru
        if range_key == "1d" and len(candles) > 120:
            candles = candles[-120:]

        if len(candles) < 15:
            raise ValueError("Jumlah candle valid kurang dari 15 bar.")

        reg_price = meta.get("regularMarketPrice")
        # Hindari chartPreviousClose untuk range > 1d karena itu harga awal periode (mis. 1 tahun lalu), bukan kemarin
        prev_close = meta.get("previousClose")
        if not prev_close:
            if len(candles) >= 2 and not is_intraday:
                prev_close = candles[-2]["close"]
            elif is_intraday:
                prev_close = meta.get("chartPreviousClose") or candles[0]["open"]
            else:
                prev_close = candles[-1]["open"]
        live_quote = None
        if reg_price and prev_close:
            chg = round(float(reg_price) - float(prev_close), 2)
            chg_pct = round((chg / float(prev_close)) * 100.0, 2) if float(prev_close) > 0 else 0.0
            live_quote = {
                "price": round(float(reg_price), 2),
                "prev_close": round(float(prev_close), 2),
                "change": chg,
                "change_pct": chg_pct,
                "day_high": meta.get("regularMarketDayHigh"),
                "day_low": meta.get("regularMarketDayLow"),
                "day_volume": meta.get("regularMarketVolume"),
            }

        preset = PRESET_MAP.get(clean_ticker)
        result = {
            "ticker": clean_ticker,
            "yahoo_symbol": yahoo_symbol,
            "name": (preset["name"] if preset else meta.get("longName") or meta.get("shortName") or clean_ticker),
            "sector": (preset["sector"] if preset else "IDX"),
            "currency": meta.get("currency") or "IDR",
            "exchange": meta.get("exchangeName") or "IDX",
            "interval": cfg["interval"],
            "is_intraday": is_intraday,
            "range_label": cfg["label"],
            "last_updated_wib": dt.datetime.now(WIB_TZ).strftime("%H:%M:%S WIB"),
            "live_quote": live_quote,
            "source": "yahoo_finance",
            "candles": candles,
        }

        _cache_put(cache_key, now, result)
        return result

    except Exception:
        sim = _generate_simulated_candles(clean_ticker, range_key)
        _cache_put(cache_key, now, sim)
        return sim
