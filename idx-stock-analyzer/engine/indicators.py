"""
Mesin perhitungan indikator teknikal, deteksi Support/Resistance,
sistem skoring sinyal, dan kalkulasi manajemen risiko berbasis ATR.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional
import numpy as np


def _to_clean_list(arr: np.ndarray, decimals: int = 2) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for v in arr:
        if v is None or (isinstance(v, (float, np.floating)) and (math.isnan(v) or math.isinf(v))):
            out.append(None)
        else:
            out.append(round(float(v), decimals))
    return out


def sma(values: np.ndarray, period: int) -> np.ndarray:
    n = len(values)
    result = np.full(n, np.nan, dtype=float)
    if n < period or period <= 0:
        return result
    cumsum = np.cumsum(np.insert(values, 0, 0.0))
    result[period - 1 :] = (cumsum[period:] - cumsum[:-period]) / period
    return result


def ema(values: np.ndarray, period: int) -> np.ndarray:
    n = len(values)
    result = np.full(n, np.nan, dtype=float)
    if n < period or period <= 0:
        return result
    alpha = 2.0 / (period + 1.0)
    result[period - 1] = float(np.mean(values[:period]))
    for i in range(period, n):
        result[i] = alpha * values[i] + (1.0 - alpha) * result[i - 1]
    return result


def rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    result = np.full(n, np.nan, dtype=float)
    if n <= period:
        return result
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    if avg_loss == 0:
        result[period] = 100.0
    else:
        rs = avg_gain / avg_loss
        result[period] = 100.0 - (100.0 / (1.0 + rs))

    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i - 1]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i - 1]) / period
        if avg_loss == 0:
            result[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            result[i] = 100.0 - (100.0 / (1.0 + rs))
    return result


def macd(
    closes: np.ndarray, fast: int = 12, slow: int = 26, signal_period: int = 9
) -> Dict[str, np.ndarray]:
    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    macd_line = ema_fast - ema_slow

    valid_idx = np.where(~np.isnan(macd_line))[0]
    signal_line = np.full(len(closes), np.nan, dtype=float)
    if len(valid_idx) >= signal_period:
        start = int(valid_idx[0])
        sig_sub = ema(macd_line[start:], signal_period)
        signal_line[start:] = sig_sub

    hist = macd_line - signal_line
    return {
        "macd": macd_line,
        "signal": signal_line,
        "histogram": hist,
    }


def bollinger_bands(
    closes: np.ndarray, period: int = 20, num_std: float = 2.0
) -> Dict[str, np.ndarray]:
    n = len(closes)
    mid = sma(closes, period)
    upper = np.full(n, np.nan, dtype=float)
    lower = np.full(n, np.nan, dtype=float)
    pct_b = np.full(n, np.nan, dtype=float)
    bandwidth = np.full(n, np.nan, dtype=float)

    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        std = float(np.std(window, ddof=0))
        upper[i] = mid[i] + num_std * std
        lower[i] = mid[i] - num_std * std
        band_width = upper[i] - lower[i]
        if band_width > 0:
            pct_b[i] = (closes[i] - lower[i]) / band_width
        if mid[i] > 0:
            bandwidth[i] = (band_width / mid[i]) * 100.0

    return {
        "upper": upper,
        "middle": mid,
        "lower": lower,
        "pct_b": pct_b,
        "bandwidth": bandwidth,
    }


def stochastic(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    k_period: int = 14,
    d_period: int = 3,
) -> Dict[str, np.ndarray]:
    n = len(closes)
    k = np.full(n, np.nan, dtype=float)
    for i in range(k_period - 1, n):
        highest = float(np.max(highs[i - k_period + 1 : i + 1]))
        lowest = float(np.min(lows[i - k_period + 1 : i + 1]))
        denom = highest - lowest
        if denom > 0:
            k[i] = ((closes[i] - lowest) / denom) * 100.0
        else:
            k[i] = 50.0

    valid_idx = np.where(~np.isnan(k))[0]
    d = np.full(n, np.nan, dtype=float)
    if len(valid_idx) >= d_period:
        start = int(valid_idx[0])
        d[start:] = sma(k[start:], d_period)

    return {"k": k, "d": d}


def atr(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14
) -> np.ndarray:
    """Wilder's RMA ATR persis seperti Pine Script ta.atr(period)."""
    n = len(closes)
    result = np.full(n, np.nan, dtype=float)
    if n < period or period <= 0:
        return result
    tr = np.zeros(n, dtype=float)
    tr[0] = highs[0] - lows[0]
    for i in range(1, n):
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
    # Seed RMA dengan SMA dari period bar pertama (index 0 .. period-1)
    result[period - 1] = float(np.mean(tr[:period]))
    alpha = 1.0 / period
    for i in range(period, n):
        result[i] = alpha * tr[i] + (1.0 - alpha) * result[i - 1]
    return result


def supertrend(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    period: int = 10,
    multiplier: float = 3.0,
) -> Dict[str, Any]:
    """
    Implementasi persis TradingView Pine Script ta.supertrend(factor, atrPeriod).
    - src = (high + low) / 2
    - atr = ta.atr(period) (Wilder's RMA)
    - upperBand / lowerBand dengan persistence rule Pine Script
    - Mengembalikan up (bullish), down (bearish), direction (+1/-1), dan sinyal flip BUY/SELL.
    """
    n = len(closes)
    atr_arr = atr(highs, lows, closes, period)
    hl2 = (highs + lows) / 2.0

    upper_band = np.full(n, np.nan, dtype=float)
    lower_band = np.full(n, np.nan, dtype=float)
    direction = np.zeros(n, dtype=int)  # +1 = bullish (hijau), -1 = bearish (merah)
    st_val = np.full(n, np.nan, dtype=float)
    st_up = np.full(n, np.nan, dtype=float)
    st_down = np.full(n, np.nan, dtype=float)
    signals: List[Dict[str, Any]] = []

    start = period - 1
    if n <= start:
        return {"up": st_up, "down": st_down, "direction": direction, "signals": signals}

    for i in range(start, n):
        if np.isnan(atr_arr[i]):
            continue
        ub = hl2[i] + multiplier * atr_arr[i]
        lb = hl2[i] - multiplier * atr_arr[i]

        if i == start or np.isnan(atr_arr[i - 1]):
            upper_band[i] = ub
            lower_band[i] = lb
            # Pine Script default awal: direction = bearish (-1) sampai close menembus upperBand
            direction[i] = 1 if closes[i] > ub else -1
            st_val[i] = lower_band[i] if direction[i] == 1 else upper_band[i]
        else:
            prev_lb = lower_band[i - 1]
            prev_ub = upper_band[i - 1]
            # Pine Script band persistence:
            lower_band[i] = lb if (lb > prev_lb or closes[i - 1] < prev_lb) else prev_lb
            upper_band[i] = ub if (ub < prev_ub or closes[i - 1] > prev_ub) else prev_ub

            prev_dir = direction[i - 1]
            if prev_dir == -1:
                direction[i] = 1 if closes[i] > upper_band[i] else -1
            else:
                direction[i] = -1 if closes[i] < lower_band[i] else 1

            st_val[i] = lower_band[i] if direction[i] == 1 else upper_band[i]

            if direction[i] != prev_dir:
                signals.append({
                    "index": i,
                    "type": "BUY" if direction[i] == 1 else "SELL",
                    "price": round(float(closes[i]), 2),
                    "st_level": round(float(st_val[i]), 2),
                })

        if direction[i] == 1:
            st_up[i] = st_val[i]
        else:
            st_down[i] = st_val[i]

    return {"up": st_up, "down": st_down, "direction": direction, "signals": signals}


def vwap(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    volumes: np.ndarray,
    window: int = 20,
) -> np.ndarray:
    """Rolling VWAP (20-bar) agar akurat baik di chart harian maupun intraday."""
    n = len(closes)
    out = np.full(n, np.nan, dtype=float)
    tp = (highs + lows + closes) / 3.0
    tpv = tp * volumes
    for i in range(n):
        start = max(0, i - window + 1)
        vol_sum = float(np.sum(volumes[start : i + 1]))
        if vol_sum > 0:
            out[i] = float(np.sum(tpv[start : i + 1])) / vol_sum
        else:
            out[i] = float(tp[i])
    return out


def ichimoku(
    highs: np.ndarray,
    lows: np.ndarray,
    tenkan_p: int = 9,
    kijun_p: int = 26,
    senkou_b_p: int = 52,
) -> Dict[str, np.ndarray]:
    n = len(highs)
    tenkan = np.full(n, np.nan, dtype=float)
    kijun = np.full(n, np.nan, dtype=float)
    senkou_a = np.full(n, np.nan, dtype=float)
    senkou_b = np.full(n, np.nan, dtype=float)

    for i in range(tenkan_p - 1, n):
        tenkan[i] = (float(np.max(highs[i - tenkan_p + 1 : i + 1])) + float(np.min(lows[i - tenkan_p + 1 : i + 1]))) / 2.0
    for i in range(kijun_p - 1, n):
        kijun[i] = (float(np.max(highs[i - kijun_p + 1 : i + 1])) + float(np.min(lows[i - kijun_p + 1 : i + 1]))) / 2.0
    for i in range(kijun_p - 1, n):
        if not np.isnan(tenkan[i]) and not np.isnan(kijun[i]):
            senkou_a[i] = (tenkan[i] + kijun[i]) / 2.0
    for i in range(senkou_b_p - 1, n):
        senkou_b[i] = (float(np.max(highs[i - senkou_b_p + 1 : i + 1])) + float(np.min(lows[i - senkou_b_p + 1 : i + 1]))) / 2.0

    return {"tenkan": tenkan, "kijun": kijun, "senkou_a": senkou_a, "senkou_b": senkou_b}


def adx(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14
) -> Dict[str, np.ndarray]:
    n = len(closes)
    adx_arr = np.full(n, np.nan, dtype=float)
    plus_di = np.full(n, np.nan, dtype=float)
    minus_di = np.full(n, np.nan, dtype=float)
    if n <= period * 2:
        return {"adx": adx_arr, "plus_di": plus_di, "minus_di": minus_di}

    tr = np.zeros(n, dtype=float)
    pdm = np.zeros(n, dtype=float)
    mdm = np.zeros(n, dtype=float)
    for i in range(1, n):
        up_move = highs[i] - highs[i - 1]
        down_move = lows[i - 1] - lows[i]
        pdm[i] = up_move if (up_move > down_move and up_move > 0) else 0.0
        mdm[i] = down_move if (down_move > up_move and down_move > 0) else 0.0
        tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))

    sm_tr = float(np.sum(tr[1 : period + 1]))
    sm_pdm = float(np.sum(pdm[1 : period + 1]))
    sm_mdm = float(np.sum(mdm[1 : period + 1]))
    dx = np.full(n, np.nan, dtype=float)

    for i in range(period, n):
        if i > period:
            sm_tr = sm_tr - (sm_tr / period) + tr[i]
            sm_pdm = sm_pdm - (sm_pdm / period) + pdm[i]
            sm_mdm = sm_mdm - (sm_mdm / period) + mdm[i]
        if sm_tr > 0:
            pdi = 100.0 * (sm_pdm / sm_tr)
            mdi = 100.0 * (sm_mdm / sm_tr)
            plus_di[i] = pdi
            minus_di[i] = mdi
            denom = pdi + mdi
            dx[i] = (100.0 * abs(pdi - mdi) / denom) if denom > 0 else 0.0

    first_adx_idx = period * 2 - 1
    valid_dx = dx[period : first_adx_idx + 1]
    if not np.any(np.isnan(valid_dx)):
        adx_arr[first_adx_idx] = float(np.mean(valid_dx))
        for i in range(first_adx_idx + 1, n):
            if not np.isnan(dx[i]):
                adx_arr[i] = (adx_arr[i - 1] * (period - 1) + dx[i]) / period

    return {"adx": adx_arr, "plus_di": plus_di, "minus_di": minus_di}


def detect_support_resistance(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    window: int = 5,
    max_levels: int = 3,
) -> Dict[str, List[float]]:
    """
    Deteksi level Support & Resistance berbasis swing high/low lokal
    yang dikelompokkan (clustered) berdasarkan toleransi persentase.
    """
    n = len(closes)
    if n < window * 2 + 1:
        return {"support": [], "resistance": []}

    current_price = float(closes[-1])
    swing_highs: List[float] = []
    swing_lows: List[float] = []

    lookback_start = max(window, n - 140)
    for i in range(lookback_start, n - window):
        if highs[i] == np.max(highs[i - window : i + window + 1]):
            swing_highs.append(float(highs[i]))
        if lows[i] == np.min(lows[i - window : i + window + 1]):
            swing_lows.append(float(lows[i]))

    def cluster_levels(levels: List[float], tolerance: float = 0.022) -> List[float]:
        if not levels:
            return []
        sorted_lv = sorted(levels)
        clusters: List[List[float]] = [[sorted_lv[0]]]
        for lv in sorted_lv[1:]:
            ref = clusters[-1][-1]
            if ref > 0 and abs(lv - ref) / ref <= tolerance:
                clusters[-1].append(lv)
            else:
                clusters.append([lv])
        # Urutkan berdasarkan jumlah sentuhan lalu rata-rata level
        clustered = [round(float(np.mean(c)), 0) for c in clusters]
        return clustered

    all_candidates = cluster_levels(swing_highs + swing_lows)

    supports = sorted(
        [lv for lv in all_candidates if lv < current_price * 0.995], reverse=True
    )[:max_levels]
    resistances = sorted(
        [lv for lv in all_candidates if lv > current_price * 1.005]
    )[:max_levels]

    # Tambahkan fallback dari min/max 20-60 hari jika kosong
    recent_low = round(float(np.min(lows[max(0, n - 40) :])), 0)
    recent_high = round(float(np.max(highs[max(0, n - 40) :])), 0)
    if not supports and recent_low < current_price:
        supports.append(recent_low)
    if not resistances and recent_high > current_price:
        resistances.append(recent_high)

    return {"support": supports, "resistance": resistances}


def _last_valid(arr: np.ndarray, offset: int = 0) -> Optional[float]:
    idx = len(arr) - 1 - offset
    if idx < 0 or idx >= len(arr):
        return None
    val = arr[idx]
    if np.isnan(val) or np.isinf(val):
        return None
    return float(val)


def analyze_ohlcv(
    candles: List[Dict[str, Any]],
    st_period: int = 10,
    st_mult: float = 3.0,
    custom_ma_type: str = "EMA",
    custom_ma_period: int = 100,
) -> Dict[str, Any]:
    """
    Menjalankan seluruh analisis teknikal pada array candle OHLCV.
    Tiap candle: {"time": "YYYY-MM-DD" | int, "open": float, "high": float, "low": float, "close": float, "volume": int}
    """
    if not candles or len(candles) < 15:
        raise ValueError("Data historis terlalu sedikit untuk analisis teknikal (minimal 15 hari).")

    opens = np.array([float(c["open"]) for c in candles], dtype=float)
    highs = np.array([float(c["high"]) for c in candles], dtype=float)
    lows = np.array([float(c["low"]) for c in candles], dtype=float)
    closes = np.array([float(c["close"]) for c in candles], dtype=float)
    volumes = np.array([float(c["volume"]) for c in candles], dtype=float)

    ema9 = ema(closes, 9)
    ema20 = ema(closes, 20)
    sma50 = sma(closes, 50)
    sma200 = sma(closes, 200)
    custom_ma_p = max(2, min(250, int(custom_ma_period)))
    custom_ma_t = "SMA" if str(custom_ma_type).upper() == "SMA" else "EMA"
    custom_ma = sma(closes, custom_ma_p) if custom_ma_t == "SMA" else ema(closes, custom_ma_p)

    rsi14 = rsi(closes, 14)
    macd_res = macd(closes, 12, 26, 9)
    bb_res = bollinger_bands(closes, 20, 2.0)
    stoch_res = stochastic(highs, lows, closes, 14, 3)
    atr14 = atr(highs, lows, closes, 14)
    vol_sma20 = sma(volumes, 20)
    st_res = supertrend(highs, lows, closes, max(3, min(50, int(st_period))), max(0.5, min(10.0, float(st_mult))))
    vwap_arr = vwap(highs, lows, closes, volumes, 20)
    ichi_res = ichimoku(highs, lows, 9, 26, 52)
    adx_res = adx(highs, lows, closes, 14)

    sr_levels = detect_support_resistance(highs, lows, closes)

    # Snapshot nilai terakhir
    last_close = float(closes[-1])
    prev_close = float(closes[-2]) if len(closes) >= 2 else last_close
    change = last_close - prev_close
    change_pct = (change / prev_close * 100.0) if prev_close > 0 else 0.0

    last_ema20 = _last_valid(ema20)
    last_sma50 = _last_valid(sma50)
    last_sma200 = _last_valid(sma200)
    last_rsi = _last_valid(rsi14)
    prev_rsi = _last_valid(rsi14, 1)
    last_macd = _last_valid(macd_res["macd"])
    last_macd_sig = _last_valid(macd_res["signal"])
    last_macd_hist = _last_valid(macd_res["histogram"])
    prev_macd_hist = _last_valid(macd_res["histogram"], 1)
    last_bb_upper = _last_valid(bb_res["upper"])
    last_bb_lower = _last_valid(bb_res["lower"])
    last_bb_pctb = _last_valid(bb_res["pct_b"])
    last_stoch_k = _last_valid(stoch_res["k"])
    last_stoch_d = _last_valid(stoch_res["d"])
    last_atr = _last_valid(atr14)
    last_vol = float(volumes[-1])
    last_vol_sma = _last_valid(vol_sma20)
    rvol = (last_vol / last_vol_sma) if (last_vol_sma and last_vol_sma > 0) else 1.0
    last_st_dir = int(st_res["direction"][-1]) if len(st_res["direction"]) else 0
    last_st_val = _last_valid(st_res["up"]) if last_st_dir == 1 else _last_valid(st_res["down"])
    last_adx = _last_valid(adx_res["adx"])
    last_vwap = _last_valid(vwap_arr)

    # --- Sistem Skoring Sinyal (-100 s/d +100) ---
    score = 0.0
    reasons: List[Dict[str, str]] = []

    # 1. Struktur Tren Moving Average (bobot hingga +-30)
    if last_ema20 is not None:
        if last_close > last_ema20:
            score += 10
            reasons.append({
                "indicator": "EMA 20",
                "bias": "bullish",
                "detail": f"Harga ({last_close:,.0f}) berada di atas EMA 20 ({last_ema20:,.0f}), momentum jangka pendek positif."
            })
        else:
            score -= 10
            reasons.append({
                "indicator": "EMA 20",
                "bias": "bearish",
                "detail": f"Harga ({last_close:,.0f}) di bawah EMA 20 ({last_ema20:,.0f}), tekanan jangka pendek masih turun."
            })

    if last_ema20 is not None and last_sma50 is not None:
        if last_ema20 > last_sma50:
            score += 12
            reasons.append({
                "indicator": "MA Cross (20/50)",
                "bias": "bullish",
                "detail": f"EMA 20 ({last_ema20:,.0f}) di atas SMA 50 ({last_sma50:,.0f}) — struktur tren menengah bullish."
            })
        else:
            score -= 12
            reasons.append({
                "indicator": "MA Cross (20/50)",
                "bias": "bearish",
                "detail": f"EMA 20 ({last_ema20:,.0f}) di bawah SMA 50 ({last_sma50:,.0f}) — tren menengah cenderung bearish."
            })

    if last_sma200 is not None:
        if last_close > last_sma200:
            score += 8
            reasons.append({
                "indicator": "SMA 200",
                "bias": "bullish",
                "detail": f"Harga di atas SMA 200 ({last_sma200:,.0f}), tren jangka panjang masih terjaga."
            })
        else:
            score -= 8
            reasons.append({
                "indicator": "SMA 200",
                "bias": "bearish",
                "detail": f"Harga di bawah SMA 200 ({last_sma200:,.0f}), berada di area tren turun jangka panjang."
            })

    # 2. RSI 14 (bobot hingga +-22)
    if last_rsi is not None:
        if last_rsi < 30:
            score += 20
            reasons.append({
                "indicator": "RSI (14)",
                "bias": "bullish",
                "detail": f"RSI di level {last_rsi:.1f} (Oversold / jenuh jual), berpotensi rebound teknikal."
            })
        elif last_rsi < 45 and prev_rsi is not None and last_rsi > prev_rsi:
            score += 8
            reasons.append({
                "indicator": "RSI (14)",
                "bias": "bullish",
                "detail": f"RSI ({last_rsi:.1f}) mulai berbalik naik dari area bawah."
            })
        elif last_rsi > 70:
            score -= 20
            reasons.append({
                "indicator": "RSI (14)",
                "bias": "bearish",
                "detail": f"RSI di level {last_rsi:.1f} (Overbought / jenuh beli), rawan koreksi atau profit taking."
            })
        elif 50 <= last_rsi <= 68:
            score += 8
            reasons.append({
                "indicator": "RSI (14)",
                "bias": "bullish",
                "detail": f"RSI di zona sehat {last_rsi:.1f}, momentum beli terkendali."
            })
        else:
            reasons.append({
                "indicator": "RSI (14)",
                "bias": "neutral",
                "detail": f"RSI di area netral ({last_rsi:.1f})."
            })

    # 3. MACD (bobot hingga +-22)
    if last_macd is not None and last_macd_sig is not None and last_macd_hist is not None:
        crossed_up = prev_macd_hist is not None and prev_macd_hist <= 0 and last_macd_hist > 0
        crossed_down = prev_macd_hist is not None and prev_macd_hist >= 0 and last_macd_hist < 0
        if crossed_up:
            score += 22
            reasons.append({
                "indicator": "MACD",
                "bias": "bullish",
                "detail": "Terjadi Bullish Crossover MACD (garis MACD memotong ke atas garis sinyal)."
            })
        elif crossed_down:
            score -= 22
            reasons.append({
                "indicator": "MACD",
                "bias": "bearish",
                "detail": "Terjadi Bearish Crossover MACD (garis MACD memotong ke bawah garis sinyal)."
            })
        elif last_macd > last_macd_sig:
            score += 12
            reasons.append({
                "indicator": "MACD",
                "bias": "bullish",
                "detail": f"MACD ({last_macd:.1f}) di atas garis sinyal ({last_macd_sig:.1f}), histogram positif."
            })
        else:
            score -= 12
            reasons.append({
                "indicator": "MACD",
                "bias": "bearish",
                "detail": f"MACD ({last_macd:.1f}) di bawah garis sinyal ({last_macd_sig:.1f}), momentum melemah."
            })

    # 4. Bollinger Bands (bobot hingga +-12)
    if last_bb_pctb is not None and last_bb_lower is not None and last_bb_upper is not None:
        if last_bb_pctb <= 0.10:
            score += 12
            reasons.append({
                "indicator": "Bollinger Bands",
                "bias": "bullish",
                "detail": f"Harga menyentuh/mendekati Lower Band ({last_bb_lower:,.0f}), potensi pantulan harga."
            })
        elif last_bb_pctb >= 0.92:
            score -= 10
            reasons.append({
                "indicator": "Bollinger Bands",
                "bias": "bearish",
                "detail": f"Harga mendekati/menembus Upper Band ({last_bb_upper:,.0f}), jangka pendek sudah teregang."
            })

    # 5. Stochastic Oscillator (bobot hingga +-8)
    if last_stoch_k is not None and last_stoch_d is not None:
        if last_stoch_k < 20 and last_stoch_k > last_stoch_d:
            score += 8
            reasons.append({
                "indicator": "Stochastic",
                "bias": "bullish",
                "detail": f"Stochastic %K ({last_stoch_k:.1f}) memotong ke atas %D ({last_stoch_d:.1f}) di zona oversold."
            })
        elif last_stoch_k > 80 and last_stoch_k < last_stoch_d:
            score -= 8
            reasons.append({
                "indicator": "Stochastic",
                "bias": "bearish",
                "detail": f"Stochastic %K ({last_stoch_k:.1f}) memotong ke bawah %D ({last_stoch_d:.1f}) di zona overbought."
            })

    # 6. Konfirmasi Volume (bobot hingga +-10)
    if rvol >= 1.5:
        if change_pct > 0.3:
            score += 10
            reasons.append({
                "indicator": "Volume (RVOL)",
                "bias": "bullish",
                "detail": f"Lonjakan volume {rvol:.2f}x rata-rata 20 hari disertai kenaikan harga (+{change_pct:.2f}%)."
            })
        elif change_pct < -0.3:
            score -= 10
            reasons.append({
                "indicator": "Volume (RVOL)",
                "bias": "bearish",
                "detail": f"Tekanan jual besar dengan volume {rvol:.2f}x rata-rata ({change_pct:.2f}%)."
            })

    # 7. Supertrend (bobot +-10)
    if last_st_dir == 1 and last_st_val is not None:
        score += 10
        reasons.append({
            "indicator": f"Supertrend ({st_period},{st_mult:g})",
            "bias": "bullish",
            "detail": f"Supertrend dalam fase BULLISH (support dinamis di Rp {last_st_val:,.0f})."
        })
    elif last_st_dir == -1 and last_st_val is not None:
        score -= 10
        reasons.append({
            "indicator": f"Supertrend ({st_period},{st_mult:g})",
            "bias": "bearish",
            "detail": f"Supertrend dalam fase BEARISH (resistance dinamis di Rp {last_st_val:,.0f})."
        })

    # Clamp score -100..+100
    score = max(-100.0, min(100.0, score))
    score_int = int(round(score))

    if score_int >= 45:
        signal_label = "STRONG BUY"
        signal_id = "Sangat Bullish"
    elif score_int >= 18:
        signal_label = "BUY"
        signal_id = "Bullish"
    elif score_int <= -45:
        signal_label = "STRONG SELL"
        signal_id = "Sangat Bearish"
    elif score_int <= -18:
        signal_label = "SELL"
        signal_id = "Bearish"
    else:
        signal_label = "NEUTRAL"
        signal_id = "Netral / Sideways"

    # Klasifikasi Tren
    if last_ema20 is not None and last_sma50 is not None:
        if last_close > last_ema20 > last_sma50:
            trend = "Uptrend"
        elif last_close < last_ema20 < last_sma50:
            trend = "Downtrend"
        else:
            trend = "Sideways / Transisi"
    else:
        trend = "Sideways"

    # --- Rencana Manajemen Risiko (berbasis ATR & Support/Resistance) ---
    atr_val = last_atr if (last_atr and last_atr > 0) else last_close * 0.025
    nearest_support = sr_levels["support"][0] if sr_levels["support"] else round(last_close - 1.5 * atr_val, 0)
    nearest_resistance = sr_levels["resistance"][0] if sr_levels["resistance"] else round(last_close + 2.5 * atr_val, 0)

    # Stop loss konservatif: 1.5x ATR di bawah harga saat ini (atau sedikit di bawah support terdekat jika wajar)
    stop_loss = round(max(last_close - 1.5 * atr_val, last_close * 0.90), 0)
    if nearest_support < last_close and (last_close - nearest_support) / last_close <= 0.08:
        stop_loss = round(nearest_support * 0.99, 0)

    risk_per_share = max(1.0, last_close - stop_loss)
    tp1 = round(last_close + risk_per_share * 1.5, 0)
    tp2 = round(last_close + risk_per_share * 2.5, 0)
    if nearest_resistance > last_close * 1.02:
        tp1 = round(min(tp1, nearest_resistance), 0) if nearest_resistance > last_close + risk_per_share * 0.8 else tp1

    rr_ratio = round((tp2 - last_close) / risk_per_share, 2) if risk_per_share > 0 else 0.0
    sl_pct = round(((stop_loss - last_close) / last_close) * 100.0, 2)
    tp1_pct = round(((tp1 - last_close) / last_close) * 100.0, 2)
    tp2_pct = round(((tp2 - last_close) / last_close) * 100.0, 2)

    # Return time-series lengkap untuk grafik
    times = [c["time"] for c in candles]
    st_markers = [
        {"time": times[sig["index"]], "type": sig["type"], "price": sig["price"]}
        for sig in st_res["signals"]
        if 0 <= sig["index"] < len(times)
    ]

    return {
        "summary": {
            "close": round(last_close, 2),
            "open": round(float(opens[-1]), 2),
            "high": round(float(highs[-1]), 2),
            "low": round(float(lows[-1]), 2),
            "prev_close": round(prev_close, 2),
            "change": round(change, 2),
            "change_pct": round(change_pct, 2),
            "volume": int(last_vol),
            "avg_volume_20": int(round(last_vol_sma)) if last_vol_sma else int(last_vol),
            "rvol": round(rvol, 2),
            "period_high": round(float(np.max(highs)), 2),
            "period_low": round(float(np.min(lows)), 2),
            "trend": trend,
            "score": score_int,
            "signal": signal_label,
            "signal_id": signal_id,
            "rsi": round(last_rsi, 2) if last_rsi is not None else None,
            "macd": round(last_macd, 2) if last_macd is not None else None,
            "macd_signal": round(last_macd_sig, 2) if last_macd_sig is not None else None,
            "macd_hist": round(last_macd_hist, 2) if last_macd_hist is not None else None,
            "ema20": round(last_ema20, 2) if last_ema20 is not None else None,
            "sma50": round(last_sma50, 2) if last_sma50 is not None else None,
            "sma200": round(last_sma200, 2) if last_sma200 is not None else None,
            "atr": round(atr_val, 2),
            "atr_pct": round((atr_val / last_close) * 100.0, 2) if last_close > 0 else 0.0,
            "stoch_k": round(last_stoch_k, 2) if last_stoch_k is not None else None,
            "stoch_d": round(last_stoch_d, 2) if last_stoch_d is not None else None,
            "supertrend_dir": "BULLISH" if last_st_dir == 1 else ("BEARISH" if last_st_dir == -1 else "NEUTRAL"),
            "supertrend_val": round(last_st_val, 2) if last_st_val is not None else None,
            "adx": round(last_adx, 2) if last_adx is not None else None,
            "vwap": round(last_vwap, 2) if last_vwap is not None else None,
            "custom_ma_label": f"{custom_ma_t}({custom_ma_p})",
            "bb_upper": round(last_bb_upper, 2) if last_bb_upper is not None else None,
            "bb_lower": round(last_bb_lower, 2) if last_bb_lower is not None else None,
            "bb_pctb": round(last_bb_pctb, 3) if last_bb_pctb is not None else None,
            "nearest_support": nearest_support,
            "nearest_resistance": nearest_resistance,
            "factors": {
                "above_ema20": bool(last_ema20 is not None and last_close > last_ema20),
                "above_sma50": bool(last_sma50 is not None and last_close > last_sma50),
                "above_sma200": bool(last_sma200 is not None and last_close > last_sma200),
                "golden_cross_20_50": bool(last_ema20 is not None and last_sma50 is not None and last_ema20 > last_sma50),
                "macd_bullish": bool(last_macd_hist is not None and last_macd_hist > 0),
                "macd_crossover": bool(prev_macd_hist is not None and last_macd_hist is not None and prev_macd_hist <= 0 and last_macd_hist > 0),
                "stoch_oversold": bool(last_stoch_k is not None and last_stoch_k < 25),
                "stoch_overbought": bool(last_stoch_k is not None and last_stoch_k > 75),
                "bb_near_lower": bool(last_bb_pctb is not None and last_bb_pctb <= 0.20),
                "bb_near_upper": bool(last_bb_pctb is not None and last_bb_pctb >= 0.85),
                "near_support": bool(nearest_support and nearest_support < last_close and ((last_close - nearest_support) / last_close) <= 0.035),
                "near_resistance": bool(nearest_resistance and nearest_resistance > last_close and ((nearest_resistance - last_close) / last_close) <= 0.035),
            },
        },
        "support_resistance": sr_levels,
        "reasons": reasons,
        "risk_plan": {
            "entry": round(last_close, 0),
            "stop_loss": stop_loss,
            "stop_loss_pct": sl_pct,
            "tp1": tp1,
            "tp1_pct": tp1_pct,
            "tp2": tp2,
            "tp2_pct": tp2_pct,
            "risk_reward": rr_ratio,
        },
        "candles": candles,
        "series": {
            "time": times,
            "ema9": _to_clean_list(ema9, 2),
            "ema20": _to_clean_list(ema20, 2),
            "sma50": _to_clean_list(sma50, 2),
            "sma200": _to_clean_list(sma200, 2),
            "custom_ma": _to_clean_list(custom_ma, 2),
            "bb_upper": _to_clean_list(bb_res["upper"], 2),
            "bb_middle": _to_clean_list(bb_res["middle"], 2),
            "bb_lower": _to_clean_list(bb_res["lower"], 2),
            "supertrend_up": _to_clean_list(st_res["up"], 2),
            "supertrend_down": _to_clean_list(st_res["down"], 2),
            "supertrend_signals": st_markers,
            "vwap": _to_clean_list(vwap_arr, 2),
            "ichi_tenkan": _to_clean_list(ichi_res["tenkan"], 2),
            "ichi_kijun": _to_clean_list(ichi_res["kijun"], 2),
            "ichi_senkou_a": _to_clean_list(ichi_res["senkou_a"], 2),
            "ichi_senkou_b": _to_clean_list(ichi_res["senkou_b"], 2),
            "rsi": _to_clean_list(rsi14, 2),
            "macd": _to_clean_list(macd_res["macd"], 2),
            "macd_signal": _to_clean_list(macd_res["signal"], 2),
            "macd_hist": _to_clean_list(macd_res["histogram"], 2),
            "stoch_k": _to_clean_list(stoch_res["k"], 2),
            "stoch_d": _to_clean_list(stoch_res["d"], 2),
            "adx": _to_clean_list(adx_res["adx"], 2),
            "plus_di": _to_clean_list(adx_res["plus_di"], 2),
            "minus_di": _to_clean_list(adx_res["minus_di"], 2),
        },
    }
