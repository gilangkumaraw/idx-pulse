"""Unit test untuk mesin analisis teknikal & pengambil data saham IDX."""

import unittest
import numpy as np

from engine.custom_screener import evaluate_custom_rules
from engine.data_fetcher import fetch_idx_candles, normalize_idx_ticker
from engine.tradingview_scanner import _parse_row, tv_recommend_label
from engine.indicators import (
    analyze_ohlcv,
    atr,
    bollinger_bands,
    ema,
    macd,
    rsi,
    sma,
)


class TestIDXAnalyzer(unittest.TestCase):
    def test_normalize_ticker(self):
        self.assertEqual(normalize_idx_ticker("bbca"), ("BBCA", "BBCA.JK"))
        self.assertEqual(normalize_idx_ticker("TLKM.JK"), ("TLKM", "TLKM.JK"))
        self.assertEqual(normalize_idx_ticker("^JKSE"), ("IHSG", "^JKSE"))
        self.assertEqual(normalize_idx_ticker("ihsg"), ("IHSG", "^JKSE"))

    def test_sma_and_ema(self):
        arr = np.array([10.0, 20.0, 30.0, 40.0, 50.0])
        s = sma(arr, 3)
        self.assertTrue(np.isnan(s[0]))
        self.assertAlmostEqual(s[2], 20.0)
        self.assertAlmostEqual(s[4], 40.0)

        e = ema(arr, 3)
        self.assertAlmostEqual(e[2], 20.0)
        self.assertGreater(e[4], 35.0)

    def test_rsi_bounds(self):
        up = np.linspace(100.0, 200.0, 40)
        r_up = rsi(up, 14)
        self.assertGreaterEqual(r_up[-1], 95.0)

        down = np.linspace(200.0, 100.0, 40)
        r_down = rsi(down, 14)
        self.assertLessEqual(r_down[-1], 5.0)

    def test_full_pipeline(self):
        raw = fetch_idx_candles("BBCA", range_key="6mo")
        self.assertEqual(raw["ticker"], "BBCA")
        self.assertGreaterEqual(len(raw["candles"]), 50)

        res = analyze_ohlcv(raw["candles"])
        summary = res["summary"]
        self.assertIn(summary["signal"], {"STRONG BUY", "BUY", "NEUTRAL", "SELL", "STRONG SELL"})
        self.assertGreaterEqual(summary["score"], -100)
        self.assertLessEqual(summary["score"], 100)
        self.assertGreater(summary["close"], 0)
        self.assertGreater(len(res["reasons"]), 0)
        self.assertLess(res["risk_plan"]["stop_loss"], res["risk_plan"]["entry"])
        self.assertGreater(res["risk_plan"]["tp2"], res["risk_plan"]["entry"])

        # Cek panjang series konsisten
        n = len(res["candles"])
        self.assertEqual(len(res["series"]["rsi"]), n)
        self.assertEqual(len(res["series"]["macd"]), n)
        self.assertEqual(len(res["series"]["ema20"]), n)

    def test_tradingview_parser(self):
        self.assertEqual(tv_recommend_label(0.65), "STRONG BUY")
        self.assertEqual(tv_recommend_label(0.25), "BUY")
        self.assertEqual(tv_recommend_label(0.0), "NEUTRAL")
        self.assertEqual(tv_recommend_label(-0.3), "SELL")
        self.assertEqual(tv_recommend_label(-0.7), "STRONG SELL")

        sample = {
            "s": "IDX:BBCA",
            "d": [
                "BBCA", "Bank Central Asia Tbk", "Finance",
                9850, 1.55, 150, 45000000, 1.32,
                58.4, 42.1, 30.0, 9700, 9500, 9200,
                0.55, 0.7, 0.2, 22.4, 4.6, 1214000000000000, 145.0,
            ],
        }
        parsed = _parse_row(sample)
        self.assertEqual(parsed["ticker"], "BBCA")
        self.assertEqual(parsed["recommend_label"], "STRONG BUY")
        self.assertEqual(parsed["trend"], "Uptrend")
        self.assertEqual(parsed["per"], 22.4)
        self.assertEqual(parsed["pbv"], 4.6)

    def test_intraday_modes(self):
        for rk, expected_interval in [("1d", "5m"), ("5d", "15m"), ("1mo", "1h")]:
            raw = fetch_idx_candles("BBCA", range_key=rk)
            self.assertTrue(raw["is_intraday"])
            self.assertEqual(raw["interval"], expected_interval)
            self.assertIsInstance(raw["candles"][0]["time"], int)
            res = analyze_ohlcv(raw["candles"])
            self.assertGreater(res["summary"]["close"], 0)

    def test_custom_screener_rules(self):
        raw = fetch_idx_candles("BBCA", range_key="1y")
        rules = [
            {"type": "price_vs_ma", "ma_type": "SMA", "period": 100, "op": "above"},
            {"type": "ma_cross", "ma1_type": "EMA", "period1": 10, "op": "above", "ma2_type": "SMA", "period2": 30},
            {"type": "stochastic", "k_period": 5, "d_period": 3, "op": "between", "value": 0, "value2": 100},
            {"type": "rsi", "period": 7, "op": "between", "value": 0, "value2": 100},
        ]
        ev = evaluate_custom_rules(raw["candles"], rules)
        self.assertEqual(len(ev["rule_results"]), 4)
        self.assertEqual(ev["rule_results"][0]["label"], "SMA(100)")
        self.assertEqual(ev["rule_results"][1]["label"], "EMA(10)/SMA(30)")
        self.assertEqual(ev["rule_results"][2]["label"], "Stoch(5,3)")
        self.assertEqual(ev["rule_results"][3]["label"], "RSI(7)")


if __name__ == "__main__":
    unittest.main()
