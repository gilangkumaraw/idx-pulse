"""
Riset Kuantitatif & Backtest 2 Tahun Saham Indonesia (BEI / IDX).
Mempelajari data OHLCV 2 tahun terakhir pada 60 saham likuid & momentum IDX:
1. Mendeteksi semua kejadian "Ledakan Harga" (+15% dlm 10 hari / +25% dlm 20 hari).
2. Menguji Win Rate, Avg Return (10D & 20D), Max Gain, dan Max Drawdown dari:
   - Pola Candlestick (Bullish Engulfing, Hammer, Marubozu, Breakout 20D High)
   - Bollinger Bands (Squeeze + Upper Breakout, Lower Band Rebound)
   - Stochastic (14,3 & 5,3 Oversold Cross)
   - RSI (14) (Oversold Rebound, RSI > 50 Breakout)
   - MACD (12,26,9 Bullish Crossover)
   - SuperTrend (10,3 Flip BUY)
   - Volume Spike (RVOL >= 1.8x / >= 2.5x)
   - Kombinasi Multi-Faktor (Confluence)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from typing import Any, Dict, List
import numpy as np

from engine.data_fetcher import IDX_ALL_STOCKS, fetch_idx_candles
from engine.indicators import (
    adx,
    bollinger_bands,
    ema,
    macd,
    rsi,
    sma,
    stochastic,
    supertrend,
)

# Gabungan Top 45 Bluechip + 15 saham momentum/ramai BEI agar mencakup big-cap & mid-cap
EXTRA_MOMENTUM = [
    "BUMI", "DEWA", "ENRG", "PANI", "CUAN", "BRPT", "TPIA", "PTRO",
    "RAJA", "BRMS", "MDKA", "ANTM", "INCO", "HRUM", "MEDC", "AKRA",
    "ARTO", "GOTO", "BUKA", "BULL", "ESSA", "INKP", "TKIM", "ITMG",
]


def get_study_tickers(max_count: int = 60) -> List[str]:
    tickers: List[str] = []
    for item in IDX_ALL_STOCKS[:45]:
        if item["ticker"] not in tickers:
            tickers.append(item["ticker"])
    for tk in EXTRA_MOMENTUM:
        if tk not in tickers:
            tickers.append(tk)
    return tickers[:max_count]


def analyze_stock_2y(ticker: str) -> Dict[str, Any]:
    raw = fetch_idx_candles(ticker, range_key="2y")
    candles = raw["candles"]
    if raw["source"] != "yahoo_finance" or len(candles) < 120:
        return {"ticker": ticker, "ok": False, "source": raw["source"]}

    opens = np.array([float(c["open"]) for c in candles], dtype=float)
    highs = np.array([float(c["high"]) for c in candles], dtype=float)
    lows = np.array([float(c["low"]) for c in candles], dtype=float)
    closes = np.array([float(c["close"]) for c in candles], dtype=float)
    vols = np.array([float(c["volume"]) for c in candles], dtype=float)

    n = len(closes)
    ema10 = ema(closes, 10)
    ema20 = ema(closes, 20)
    sma50 = sma(closes, 50)
    rsi14 = rsi(closes, 14)
    m = macd(closes, 12, 26, 9)
    bb = bollinger_bands(closes, 20, 2.0)
    st14 = stochastic(highs, lows, closes, 14, 3)
    st5 = stochastic(highs, lows, closes, 5, 3)
    supt = supertrend(highs, lows, closes, 10, 3.0)
    adx14 = adx(highs, lows, closes, 14)
    vsma20 = sma(vols, 20)

    # Forward returns (10 hari & 20 hari bursa ke depan) + max run-up & max drawdown 20 hari
    fwd10 = np.full(n, np.nan)
    fwd20 = np.full(n, np.nan)
    max_up20 = np.full(n, np.nan)
    max_dd20 = np.full(n, np.nan)
    for i in range(n - 20):
        c0 = closes[i]
        if c0 <= 0:
            continue
        fwd10[i] = (closes[i + 10] - c0) / c0 * 100.0
        fwd20[i] = (closes[i + 20] - c0) / c0 * 100.0
        max_up20[i] = (float(np.max(highs[i + 1 : i + 21])) - c0) / c0 * 100.0
        max_dd20[i] = (float(np.min(lows[i + 1 : i + 21])) - c0) / c0 * 100.0

    # Evaluasi berbagai sinyal & kombinasi di setiap bar i (dari bar 55 s/d n-21)
    signals_triggered: Dict[str, List[Dict[str, float]]] = {}

    def record(name: str, i: int) -> None:
        if np.isnan(fwd10[i]) or np.isnan(fwd20[i]):
            return
        signals_triggered.setdefault(name, []).append({
            "fwd10": float(fwd10[i]),
            "fwd20": float(fwd20[i]),
            "max_up20": float(max_up20[i]),
            "max_dd20": float(max_dd20[i]),
        })

    # Juga catat profil H-1 dari setiap kejadian "Ledakan" (max_up20 >= 20% dan fwd10 >= 12%)
    explosion_profiles: List[Dict[str, Any]] = []
    last_exp_i = -25

    for i in range(55, n - 21):
        if any(np.isnan(x) for x in [ema20[i], sma50[i], rsi14[i], m["histogram"][i], bb["bandwidth"][i], st14["k"][i], vsma20[i]]):
            continue

        c = closes[i]
        o = opens[i]
        h = highs[i]
        l = lows[i]
        body = c - o
        rng = max(1e-6, h - l)
        rvol = vols[i] / vsma20[i] if vsma20[i] > 0 else 1.0

        # Candlestick patterns
        bull_marubozu = body > 0 and (body / rng) >= 0.72 and ((c - closes[i - 1]) / closes[i - 1] * 100.0) >= 2.5
        bull_engulfing = (
            closes[i - 1] < opens[i - 1]
            and c > o
            and o <= closes[i - 1] * 1.005
            and c >= opens[i - 1]
        )
        lower_wick = min(o, c) - l
        hammer = lower_wick >= abs(body) * 2.0 and (h - max(o, c)) <= rng * 0.25 and c < ema20[i]
        high20 = float(np.max(highs[i - 20 : i]))
        breakout_20d = c > high20 and closes[i - 1] <= high20

        # Bollinger Squeeze (bandwidth di 25% terendah selama 60 hari terakhir)
        bw_win = bb["bandwidth"][max(20, i - 60) : i + 1]
        bw_valid = bw_win[~np.isnan(bw_win)]
        bb_squeeze = len(bw_valid) >= 20 and bb["bandwidth"][i] <= float(np.percentile(bw_valid, 25))
        bb_upper_break = bb["pct_b"][i] >= 0.95 and bb["pct_b"][i - 1] < 0.95
        bb_lower_rebound = bb["pct_b"][i - 1] <= 0.08 and c > o and c > closes[i - 1]

        # Stochastic
        stoch14_os_cross = st14["k"][i - 1] <= st14["d"][i - 1] and st14["k"][i] > st14["d"][i] and st14["k"][i] < 30
        stoch5_os_cross = st5["k"][i - 1] <= st5["d"][i - 1] and st5["k"][i] > st5["d"][i] and st5["k"][i] < 25

        # RSI & MACD & SuperTrend
        rsi_os_rebound = rsi14[i - 1] < 32 and rsi14[i] > rsi14[i - 1] and c > o
        rsi_break50 = rsi14[i - 1] < 50 and rsi14[i] >= 52
        macd_cross_up = m["histogram"][i - 1] <= 0 and m["histogram"][i] > 0
        st_flip_buy = supt["direction"][i - 1] == -1 and supt["direction"][i] == 1
        ema10_cross_sma50 = ema10[i - 1] <= sma50[i - 1] and ema10[i] > sma50[i]
        vol_spike = rvol >= 2.0 and c > o

        # Rekam semua sinyal tunggal
        if bull_engulfing:
            record("Candle: Bullish Engulfing", i)
        if bull_marubozu:
            record("Candle: Bullish Marubozu (>2.5%)", i)
        if hammer:
            record("Candle: Hammer (di bawah EMA20)", i)
        if breakout_20d:
            record("Breakout 20-Day High (Donchian)", i)
        if bb_lower_rebound:
            record("Bollinger: Rebound Lower Band", i)
        if bb_squeeze and bb_upper_break:
            record("Bollinger: Squeeze + Upper Breakout", i)
        if stoch14_os_cross:
            record("Stochastic(14,3): Oversold Cross (<30)", i)
        if stoch5_os_cross:
            record("Stochastic(5,3): Oversold Cross (<25)", i)
        if rsi_os_rebound:
            record("RSI(14): Rebound dari Oversold (<32)", i)
        if macd_cross_up:
            record("MACD(12,26,9): Bullish Crossover", i)
        if st_flip_buy:
            record("SuperTrend(10,3): Flip BUY", i)
        if vol_spike:
            record("Volume Spike (RVOL >= 2.0x + Hijau)", i)

        # Kombinasi Multi-Faktor (Confluence)
        if breakout_20d and rvol >= 1.8 and c > sma50[i]:
            record("KOMBO 1: Breakout 20D High + RVOL >=1.8x + >SMA50", i)
        if bb_squeeze and c > bb["upper"][i] and rvol >= 1.5:
            record("KOMBO 2: Bollinger Squeeze Breakout + RVOL >=1.5x", i)
        if st_flip_buy and rvol >= 1.5 and rsi14[i] >= 50:
            record("KOMBO 3: SuperTrend Flip BUY + Volume >=1.5x + RSI>=50", i)
        if (rsi_os_rebound or stoch14_os_cross) and bb["pct_b"][i] <= 0.25 and c > sma50[i]:
            record("KOMBO 4: Buy on Dip (Uptrend >SMA50 + Stoch/RSI Oversold + Lower BB)", i)
        if macd_cross_up and c > ema20[i] and ema20[i] > sma50[i] and rvol >= 1.3:
            record("KOMBO 5: MACD Cross + Uptrend (EMA20>SMA50) + RVOL>=1.3x", i)
        if bull_marubozu and rvol >= 2.0 and c > ema20[i] and rsi14[i] < 72:
            record("KOMBO 6: Marubozu + Volume Meledak >=2x + >EMA20", i)
        if ema10_cross_sma50 and rvol >= 1.5:
            record("KOMBO 7: Golden Cross EMA10/SMA50 + RVOL>=1.5x", i)

        # Catat profil kejadian ledakan asli (+20% max dalam 20 hari, non-overlapping)
        if max_up20[i] >= 20.0 and fwd10[i] >= 12.0 and (i - last_exp_i) >= 20:
            last_exp_i = i
            explosion_profiles.append({
                "ticker": ticker,
                "date": candles[i]["time"],
                "max_up20": round(float(max_up20[i]), 1),
                "rvol": round(float(rvol), 2),
                "rsi": round(float(rsi14[i]), 1),
                "bb_squeeze": bool(bb_squeeze),
                "above_ema20": bool(c > ema20[i]),
                "above_sma50": bool(c > sma50[i]),
                "macd_pos": bool(m["histogram"][i] > 0),
                "st_bull": bool(supt["direction"][i] == 1),
                "stoch_k": round(float(st14["k"][i]), 1),
                "breakout_20d": bool(breakout_20d),
            })

    return {
        "ticker": ticker,
        "ok": True,
        "bars": n,
        "signals": signals_triggered,
        "explosions": explosion_profiles,
    }


def run_study() -> Dict[str, Any]:
    tickers = get_study_tickers(60)
    agg_signals: Dict[str, List[Dict[str, float]]] = {}
    all_explosions: List[Dict[str, Any]] = []
    ok_stocks = 0

    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = [pool.submit(analyze_stock_2y, tk) for tk in tickers]
        for fut in as_completed(futs):
            res = fut.result()
            if not res.get("ok"):
                continue
            ok_stocks += 1
            for name, rows in res["signals"].items():
                agg_signals.setdefault(name, []).extend(rows)
            all_explosions.extend(res["explosions"])

    summary_rows = []
    for name, rows in agg_signals.items():
        if len(rows) < 15:
            continue
        f10 = np.array([r["fwd10"] for r in rows])
        f20 = np.array([r["fwd20"] for r in rows])
        mup = np.array([r["max_up20"] for r in rows])
        mdd = np.array([r["max_dd20"] for r in rows])
        win10 = float(np.mean(f10 > 0) * 100.0)
        win20 = float(np.mean(f20 > 0) * 100.0)
        big_hit = float(np.mean(mup >= 15.0) * 100.0)  # peluang naik >= +15% dalam 20 hari
        summary_rows.append({
            "pattern": name,
            "samples": len(rows),
            "win_rate_10d": round(win10, 1),
            "win_rate_20d": round(win20, 1),
            "avg_ret_10d": round(float(np.mean(f10)), 2),
            "avg_ret_20d": round(float(np.mean(f20)), 2),
            "avg_max_up_20d": round(float(np.mean(mup)), 2),
            "avg_max_dd_20d": round(float(np.mean(mdd)), 2),
            "prob_rally_15pct": round(big_hit, 1),
        })

    summary_rows.sort(key=lambda r: (r["avg_ret_20d"], r["prob_rally_15pct"]), reverse=True)

    # Ringkasan profil H-1 kejadian ledakan (+20% dalam 20 hari)
    exp_stats = {}
    if all_explosions:
        tot = len(all_explosions)
        exp_stats = {
            "total_explosions": tot,
            "pct_above_ema20": round(sum(1 for e in all_explosions if e["above_ema20"]) / tot * 100, 1),
            "pct_above_sma50": round(sum(1 for e in all_explosions if e["above_sma50"]) / tot * 100, 1),
            "pct_macd_pos": round(sum(1 for e in all_explosions if e["macd_pos"]) / tot * 100, 1),
            "pct_st_bull": round(sum(1 for e in all_explosions if e["st_bull"]) / tot * 100, 1),
            "pct_bb_squeeze": round(sum(1 for e in all_explosions if e["bb_squeeze"]) / tot * 100, 1),
            "pct_rvol_gt_15": round(sum(1 for e in all_explosions if e["rvol"] >= 1.5) / tot * 100, 1),
            "median_rsi": round(float(np.median([e["rsi"] for e in all_explosions])), 1),
            "median_rvol": round(float(np.median([e["rvol"] for e in all_explosions])), 2),
            "median_stoch_k": round(float(np.median([e["stoch_k"] for e in all_explosions])), 1),
            "top_examples": sorted(all_explosions, key=lambda e: e["max_up20"], reverse=True)[:8],
        }

    return {
        "stocks_analyzed": ok_stocks,
        "patterns": summary_rows,
        "explosion_profile": exp_stats,
    }


if __name__ == "__main__":
    report = run_study()
    print(json.dumps(report, indent=2, ensure_ascii=False))
