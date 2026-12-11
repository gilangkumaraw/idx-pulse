"""
Mesin evaluasi filter teknikal dinamis ala TradingView Screener.
Mendukung parameter periode bebas (mis. SMA/EMA 10, 20, 30, 100, 200;
Stochastic (5,3) / (14,3) / (21,5); RSI custom; MACD custom; Bollinger custom;
RVOL custom; Perubahan %; dan Jarak Support/Resistance).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import numpy as np

from engine.indicators import (
    bollinger_bands,
    detect_support_resistance,
    ema,
    macd,
    rsi,
    sma,
    stochastic,
)


def _clamp_int(val: Any, default: int, lo: int = 1, hi: int = 250) -> int:
    try:
        n = int(float(val))
        return max(lo, min(hi, n))
    except (TypeError, ValueError):
        return default


def _clamp_float(val: Any, default: float, lo: float = -10000.0, hi: float = 1000000.0) -> float:
    try:
        f = float(val)
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


def _last_two(arr: np.ndarray) -> tuple[Optional[float], Optional[float]]:
    if len(arr) == 0:
        return None, None
    cur = arr[-1]
    prev = arr[-2] if len(arr) >= 2 else np.nan
    c_val = None if (np.isnan(cur) or np.isinf(cur)) else float(cur)
    p_val = None if (np.isnan(prev) or np.isinf(prev)) else float(prev)
    return p_val, c_val


def _calc_ma(closes: np.ndarray, ma_type: str, period: int) -> np.ndarray:
    if str(ma_type).upper() == "SMA":
        return sma(closes, period)
    return ema(closes, period)


def evaluate_custom_rules(
    candles: List[Dict[str, Any]], rules: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Mengevaluasi seluruh aturan filter custom pada 1 saham.
    Mengembalikan:
      - passed: True jika SEMUA aturan terpenuhi
      - rule_results: daftar nilai terhitung tiap aturan untuk ditampilkan di tabel
    """
    if not rules:
        return {"passed": True, "rule_results": []}

    highs = np.array([float(c["high"]) for c in candles], dtype=float)
    lows = np.array([float(c["low"]) for c in candles], dtype=float)
    closes = np.array([float(c["close"]) for c in candles], dtype=float)
    volumes = np.array([float(c["volume"]) for c in candles], dtype=float)

    cur_close = float(closes[-1])
    prev_close = float(closes[-2]) if len(closes) >= 2 else cur_close
    sr_cache: Optional[Dict[str, List[float]]] = None

    all_passed = True
    results: List[Dict[str, Any]] = []

    for rule in rules:
        rtype = str(rule.get("type") or "").strip().lower()
        op = str(rule.get("op") or "above").strip().lower()
        passed = False
        label = rtype.upper()
        val_text = "-"

        if rtype == "price_vs_ma":
            ma_type = "SMA" if str(rule.get("ma_type", "EMA")).upper() == "SMA" else "EMA"
            period = _clamp_int(rule.get("period"), 20, 2, 250)
            arr = _calc_ma(closes, ma_type, period)
            p_ma, c_ma = _last_two(arr)
            label = f"{ma_type}({period})"
            if c_ma is not None:
                val_text = f"{c_ma:,.0f}"
                if op == "above":
                    passed = cur_close > c_ma
                elif op == "below":
                    passed = cur_close < c_ma
                elif op == "cross_up":
                    passed = p_ma is not None and prev_close <= p_ma and cur_close > c_ma
                elif op == "cross_down":
                    passed = p_ma is not None and prev_close >= p_ma and cur_close < c_ma

        elif rtype == "ma_cross":
            t1 = "SMA" if str(rule.get("ma1_type", "EMA")).upper() == "SMA" else "EMA"
            p1 = _clamp_int(rule.get("period1"), 10, 2, 250)
            t2 = "SMA" if str(rule.get("ma2_type", "SMA")).upper() == "SMA" else "EMA"
            p2 = _clamp_int(rule.get("period2"), 30, 2, 250)
            prev1, cur1 = _last_two(_calc_ma(closes, t1, p1))
            prev2, cur2 = _last_two(_calc_ma(closes, t2, p2))
            label = f"{t1}({p1})/{t2}({p2})"
            if cur1 is not None and cur2 is not None:
                val_text = f"{cur1:,.0f} / {cur2:,.0f}"
                if op == "above":
                    passed = cur1 > cur2
                elif op == "below":
                    passed = cur1 < cur2
                elif op == "cross_up":
                    passed = prev1 is not None and prev2 is not None and prev1 <= prev2 and cur1 > cur2
                elif op == "cross_down":
                    passed = prev1 is not None and prev2 is not None and prev1 >= prev2 and cur1 < cur2

        elif rtype == "stochastic":
            kp = _clamp_int(rule.get("k_period"), 14, 2, 100)
            dp = _clamp_int(rule.get("d_period"), 3, 1, 50)
            val1 = _clamp_float(rule.get("value"), 20.0, 0.0, 100.0)
            val2 = _clamp_float(rule.get("value2"), 80.0, 0.0, 100.0)
            st = stochastic(highs, lows, closes, kp, dp)
            pk, ck = _last_two(st["k"])
            pd, cd = _last_two(st["d"])
            label = f"Stoch({kp},{dp})"
            if ck is not None:
                val_text = f"{ck:.1f}" + (f"/{cd:.1f}" if cd is not None else "")
                if op == "below":
                    passed = ck < val1
                elif op == "above":
                    passed = ck > val1
                elif op == "between":
                    lo_v, hi_v = min(val1, val2), max(val1, val2)
                    passed = lo_v <= ck <= hi_v
                elif op == "cross_up":
                    passed = pk is not None and pd is not None and cd is not None and pk <= pd and ck > cd
                elif op == "cross_down":
                    passed = pk is not None and pd is not None and cd is not None and pk >= pd and ck < cd

        elif rtype == "rsi":
            period = _clamp_int(rule.get("period"), 14, 2, 100)
            val1 = _clamp_float(rule.get("value"), 30.0, 0.0, 100.0)
            val2 = _clamp_float(rule.get("value2"), 70.0, 0.0, 100.0)
            _, c_rsi = _last_two(rsi(closes, period))
            label = f"RSI({period})"
            if c_rsi is not None:
                val_text = f"{c_rsi:.1f}"
                if op == "below":
                    passed = c_rsi < val1
                elif op == "above":
                    passed = c_rsi > val1
                elif op == "between":
                    lo_v, hi_v = min(val1, val2), max(val1, val2)
                    passed = lo_v <= c_rsi <= hi_v

        elif rtype == "macd":
            fast = _clamp_int(rule.get("fast"), 12, 2, 100)
            slow = _clamp_int(rule.get("slow"), 26, 3, 200)
            sig = _clamp_int(rule.get("signal"), 9, 2, 100)
            m = macd(closes, fast, slow, sig)
            _, cm = _last_two(m["macd"])
            _, cs = _last_two(m["signal"])
            ph, ch = _last_two(m["histogram"])
            label = f"MACD({fast},{slow},{sig})"
            if cm is not None and cs is not None and ch is not None:
                val_text = f"{ch:+.1f}"
                if op == "bullish":
                    passed = cm > cs
                elif op == "bearish":
                    passed = cm < cs
                elif op == "cross_up":
                    passed = ph is not None and ph <= 0 and ch > 0
                elif op == "cross_down":
                    passed = ph is not None and ph >= 0 and ch < 0
                elif op == "above_zero":
                    passed = cm > 0

        elif rtype == "bollinger":
            period = _clamp_int(rule.get("period"), 20, 5, 100)
            std = _clamp_float(rule.get("std"), 2.0, 0.5, 4.0)
            bb = bollinger_bands(closes, period, std)
            _, pctb = _last_two(bb["pct_b"])
            _, mid = _last_two(bb["middle"])
            label = f"BB({period},{std:g})"
            if pctb is not None and mid is not None:
                val_text = f"%B {pctb:.2f}"
                if op == "below_lower":
                    passed = pctb <= 0.15
                elif op == "above_upper":
                    passed = pctb >= 0.85
                elif op == "above_mid":
                    passed = cur_close > mid
                elif op == "below_mid":
                    passed = cur_close < mid

        elif rtype == "rvol":
            period = _clamp_int(rule.get("period"), 20, 2, 100)
            val1 = _clamp_float(rule.get("value"), 1.5, 0.0, 100.0)
            _, vsma = _last_two(sma(volumes, period))
            rvol = (float(volumes[-1]) / vsma) if (vsma and vsma > 0) else 1.0
            label = f"RVOL({period})"
            val_text = f"{rvol:.2f}x"
            if op == "above":
                passed = rvol >= val1
            elif op == "below":
                passed = rvol <= val1

        elif rtype == "change_pct":
            val1 = _clamp_float(rule.get("value"), 1.0, -50.0, 100.0)
            val2 = _clamp_float(rule.get("value2"), 5.0, -50.0, 100.0)
            chg_pct = ((cur_close - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
            label = "Harian %"
            val_text = f"{chg_pct:+.2f}%"
            if op == "above":
                passed = chg_pct >= val1
            elif op == "below":
                passed = chg_pct <= val1
            elif op == "between":
                lo_v, hi_v = min(val1, val2), max(val1, val2)
                passed = lo_v <= chg_pct <= hi_v

        elif rtype == "near_sr":
            lv_type = "resistance" if str(rule.get("level", "support")).lower() == "resistance" else "support"
            max_pct = _clamp_float(rule.get("max_pct"), 3.5, 0.2, 30.0)
            if sr_cache is None:
                sr_cache = detect_support_resistance(highs, lows, closes)
            levels = sr_cache.get(lv_type) or []
            label = "Jarak S1" if lv_type == "support" else "Jarak R1"
            if levels and cur_close > 0:
                nearest = levels[0]
                dist_pct = abs(cur_close - nearest) / cur_close * 100.0
                val_text = f"{dist_pct:.1f}% ({nearest:,.0f})"
                passed = dist_pct <= max_pct

        else:
            # Aturan tak dikenal diabaikan agar tidak memblokir scan
            passed = True

        if not passed:
            all_passed = False

        results.append({
            "label": label,
            "value": val_text,
            "passed": passed,
        })

    return {"passed": all_passed, "rule_results": results}
