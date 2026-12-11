"""
Server Web & API Sistem Analisis Pergerakan Saham IDX (BEI).
Jalankan: python server.py
Lalu buka: http://127.0.0.1:8080
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import mimetypes
import os
from pathlib import Path
import threading
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engine.ai_advisor import answer_stock_question
from engine.custom_screener import evaluate_custom_rules
from engine.data_fetcher import (
    IDX_ALL_STOCKS,
    IDX_PRESETS,
    fetch_idx_candles,
    get_idx_market_status,
    get_universe_stocks,
)
from engine.indicators import analyze_ohlcv
from engine.tradingview_scanner import fetch_tv_batch, fetch_tv_quote

WEB_DIR = Path(__file__).resolve().parent / "web"


def _compute_local_consensus(summary: Dict[str, Any]) -> Dict[str, str]:
    """Ringkasan MA vs Oscillator dari mesin internal sebagai cadangan bila scanner TV diblokir."""
    ma_score = 0
    close_p = summary.get("close") or 0
    if summary.get("ema20"):
        ma_score += 1 if close_p > summary["ema20"] else -1
    if summary.get("sma50"):
        ma_score += 1 if close_p > summary["sma50"] else -1
    if summary.get("sma200"):
        ma_score += 1 if close_p > summary["sma200"] else -1

    osc_score = 0
    rsi_v = summary.get("rsi")
    if rsi_v is not None:
        if rsi_v < 35:
            osc_score += 1
        elif rsi_v > 65:
            osc_score -= 1
    macd_h = summary.get("macd_hist")
    if macd_h is not None:
        osc_score += 1 if macd_h > 0 else -1

    def to_lbl(val: int) -> str:
        if val >= 2:
            return "STRONG BUY"
        if val >= 1:
            return "BUY"
        if val <= -2:
            return "STRONG SELL"
        if val <= -1:
            return "SELL"
        return "NEUTRAL"

    return {
        "overall": summary.get("signal") or "NEUTRAL",
        "ma": to_lbl(ma_score),
        "osc": to_lbl(osc_score),
    }


def _analyze_one(
    ticker: str,
    range_key: str,
    force_refresh: bool = False,
    st_period: int = 10,
    st_mult: float = 3.0,
    cma_type: str = "EMA",
    cma_period: int = 100,
) -> Dict[str, Any]:
    raw = fetch_idx_candles(ticker, range_key=range_key, force_refresh=force_refresh)
    analysis = analyze_ohlcv(
        raw["candles"],
        st_period=st_period,
        st_mult=st_mult,
        custom_ma_type=cma_type,
        custom_ma_period=cma_period,
    )
    tv = fetch_tv_quote(raw["ticker"])
    market_status = get_idx_market_status()

    source = raw["source"]
    if tv is not None:
        source = "tradingview+yahoo" if raw["source"] == "yahoo_finance" else "tradingview+simulated"

    tv_symbol = "IDX:COMPOSITE" if raw["ticker"] == "IHSG" else f"IDX:{raw['ticker']}"

    return {
        "meta": {
            "ticker": raw["ticker"],
            "yahoo_symbol": raw["yahoo_symbol"],
            "tv_symbol": tv_symbol,
            "name": raw["name"],
            "sector": raw["sector"],
            "currency": "PTS" if raw["ticker"] == "IHSG" else raw["currency"],
            "is_index": raw["ticker"] == "IHSG",
            "exchange": raw["exchange"],
            "source": source,
            "tv_live": tv is not None,
            "range": range_key,
            "range_label": raw.get("range_label", range_key),
            "interval": raw.get("interval", "1d"),
            "is_intraday": raw.get("is_intraday", False),
            "last_updated_wib": raw.get("last_updated_wib", market_status["wib_time"]),
        },
        "market_status": market_status,
        "live_quote": raw.get("live_quote"),
        "local_consensus": _compute_local_consensus(analysis["summary"]),
        "tradingview": tv,
        **analysis,
    }


def _screener_item(preset: Dict[str, Any], range_key: str) -> Dict[str, Any]:
    raw = fetch_idx_candles(preset["ticker"], range_key=range_key)
    analysis = analyze_ohlcv(raw["candles"])
    s = analysis["summary"]
    return {
        "ticker": raw["ticker"],
        "name": raw["name"],
        "sector": raw["sector"],
        "source": raw["source"],
        "close": s["close"],
        "change_pct": s["change_pct"],
        "volume": s["volume"],
        "rvol": s["rvol"],
        "rsi": s["rsi"],
        "macd_hist": s["macd_hist"],
        "trend": s["trend"],
        "score": s["score"],
        "signal": s["signal"],
        "signal_id": s["signal_id"],
        "nearest_support": s["nearest_support"],
        "nearest_resistance": s["nearest_resistance"],
        "risk_reward": analysis["risk_plan"]["risk_reward"],
        "per": None,
        "pbv": None,
        "market_cap": None,
        "tv_signal": None,
        "factors": s.get("factors", {}),
    }


def _screener_from_tv(preset: Dict[str, Any], tv: Dict[str, Any]) -> Dict[str, Any]:
    close_p = tv.get("close") or preset.get("base_price", 0)
    atr_v = tv.get("atr") or (close_p * 0.025)
    sup = round(max(50.0, close_p - 1.5 * atr_v), 0)
    res = round(close_p + 2.5 * atr_v, 0)
    ema20 = tv.get("ema20")
    sma50 = tv.get("sma50")
    sma200 = tv.get("sma200")
    macd_h = tv.get("macd_hist")
    rsi_v = tv.get("rsi")
    factors = {
        "above_ema20": bool(ema20 is not None and close_p > ema20),
        "above_sma50": bool(sma50 is not None and close_p > sma50),
        "above_sma200": bool(sma200 is not None and close_p > sma200),
        "golden_cross_20_50": bool(ema20 is not None and sma50 is not None and ema20 > sma50),
        "macd_bullish": bool(macd_h is not None and macd_h > 0),
        "macd_crossover": False,
        "stoch_oversold": bool(rsi_v is not None and rsi_v < 30),
        "stoch_overbought": bool(rsi_v is not None and rsi_v > 70),
        "bb_near_lower": bool(rsi_v is not None and rsi_v < 35),
        "bb_near_upper": bool(rsi_v is not None and rsi_v > 70),
        "near_support": bool(close_p > 0 and ((close_p - sup) / close_p) <= 0.035),
        "near_resistance": bool(close_p > 0 and ((res - close_p) / close_p) <= 0.035),
    }
    return {
        "ticker": preset["ticker"],
        "name": preset["name"],
        "sector": preset["sector"],
        "source": "tradingview",
        "close": close_p,
        "change_pct": tv.get("change_pct") or 0.0,
        "volume": tv.get("volume") or 0,
        "rvol": tv.get("rvol") or 1.0,
        "rsi": rsi_v,
        "macd_hist": macd_h,
        "trend": tv.get("trend") or "Sideways",
        "score": tv.get("score") or 0,
        "signal": tv.get("recommend_label") or "NEUTRAL",
        "signal_id": tv.get("recommend_id") or "Netral",
        "nearest_support": sup,
        "nearest_resistance": res,
        "risk_reward": 1.67,
        "per": tv.get("per"),
        "pbv": tv.get("pbv"),
        "market_cap": tv.get("market_cap"),
        "tv_signal": tv.get("recommend_label"),
        "factors": factors,
    }


def _custom_screener_item(
    preset: Dict[str, Any], range_key: str, rules: List[Dict[str, Any]]
) -> Dict[str, Any]:
    raw = fetch_idx_candles(preset["ticker"], range_key=range_key)
    analysis = analyze_ohlcv(raw["candles"])
    eval_res = evaluate_custom_rules(raw["candles"], rules)
    s = analysis["summary"]
    lq = raw.get("live_quote")
    close_p = lq["price"] if (lq and lq.get("price")) else s["close"]
    chg_pct = lq["change_pct"] if (lq and lq.get("change_pct") is not None) else s["change_pct"]
    return {
        "ticker": raw["ticker"],
        "name": raw["name"],
        "sector": raw["sector"],
        "source": raw["source"],
        "close": close_p,
        "change_pct": chg_pct,
        "volume": s["volume"],
        "rvol": s["rvol"],
        "rsi": s["rsi"],
        "stoch_k": s["stoch_k"],
        "stoch_d": s["stoch_d"],
        "macd_hist": s["macd_hist"],
        "trend": s["trend"],
        "score": s["score"],
        "signal": s["signal"],
        "signal_id": s["signal_id"],
        "nearest_support": s["nearest_support"],
        "nearest_resistance": s["nearest_resistance"],
        "factors": s.get("factors", {}),
        "passed": eval_res["passed"],
        "rule_results": eval_res["rule_results"],
    }


class StockAnalyzerHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Log ringkas
        print(f"[IDX-Analyzer] {self.address_string()} - {format % args}")

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            self.send_error(404, "File tidak ditemukan")
            return
        content = file_path.read_bytes()
        mime_type, _ = mimetypes.guess_type(str(file_path))
        if not mime_type:
            mime_type = "application/octet-stream"
        if mime_type.startswith("text/") or mime_type in ("application/javascript", "application/json"):
            mime_type = f"{mime_type}; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/screener/custom", "/api/chat"):
            self.send_error(404, "Endpoint tidak ditemukan")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
            payload = json.loads(raw_body.decode("utf-8") or "{}")
        except Exception as exc:
            self._send_json({"error": f"JSON tidak valid: {exc}"}, status=400)
            return

        if parsed.path == "/api/chat":
            try:
                msg = str(payload.get("message") or "").strip()
                cur_ticker = str(payload.get("ticker") or "BBCA").strip()
                range_key = str(payload.get("range") or "1y").strip()
                history = payload.get("history") or []
                result = answer_stock_question(
                    message=msg,
                    current_ticker=cur_ticker,
                    range_key=range_key,
                    history=history if isinstance(history, list) else [],
                )
                self._send_json(result)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        range_key = str(payload.get("range") or "1y").strip()
        universe = str(payload.get("universe") or "top45").strip().lower()
        sector_filter = str(payload.get("sector") or "ALL").strip()
        signal_filter = str(payload.get("signal") or "ALL").strip().upper()
        offset = max(0, int(payload.get("offset") or 0))
        limit = max(1, min(60, int(payload.get("limit") or 45)))
        rules = payload.get("rules") or []
        if not isinstance(rules, list):
            rules = []

        full_pool = get_universe_stocks(universe=universe, sector=sector_filter)
        total_universe = len(full_pool)
        batch_targets = full_pool[offset : offset + limit]

        all_rows: List[Dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(_custom_screener_item, p, range_key, rules) for p in batch_targets]
            for fut in as_completed(futures):
                try:
                    all_rows.append(fut.result())
                except Exception:
                    pass

        matched: List[Dict[str, Any]] = []
        for r in all_rows:
            if not r["passed"]:
                continue
            if signal_filter == "BULLISH" and r["signal"] not in ("BUY", "STRONG BUY"):
                continue
            if signal_filter == "NEUTRAL" and r["signal"] != "NEUTRAL":
                continue
            if signal_filter == "BEARISH" and r["signal"] not in ("SELL", "STRONG SELL"):
                continue
            matched.append(r)

        matched.sort(key=lambda r: r["score"], reverse=True)
        live_count = sum(1 for r in all_rows if r["source"] == "yahoo_finance")
        next_offset = offset + len(batch_targets)
        has_more = next_offset < total_universe
        self._send_json({
            "range": range_key,
            "universe": universe,
            "sector": sector_filter,
            "signal": signal_filter,
            "total_universe": total_universe,
            "offset": offset,
            "batch_scanned": len(batch_targets),
            "next_offset": next_offset if has_more else None,
            "has_more": has_more,
            "count": len(matched),
            "source_summary": "yahoo_finance" if live_count > 0 else "simulated",
            "items": matched,
        })

    def do_HEAD(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html", "/api/health"):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            return
        self.send_error(404, "Endpoint tidak ditemukan")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            ai_mode = "gemini" if os.environ.get("GEMINI_API_KEY", "").strip() else "local_analyst"
            self._send_json({"status": "ok", "service": "idx-stock-analyzer", "ai_mode": ai_mode})
            return

        if path == "/api/stocks":
            sectors = sorted({p["sector"] for p in IDX_ALL_STOCKS})
            compact = [{"ticker": "IHSG", "name": "Indeks Harga Saham Gabungan (BEI)", "sector": "Indeks Utama"}] + [
                {"ticker": p["ticker"], "name": p["name"], "sector": p["sector"]}
                for p in IDX_ALL_STOCKS
            ]
            self._send_json({"total": len(IDX_ALL_STOCKS), "stocks": compact, "sectors": sectors})
            return

        if path == "/api/analyze":
            ticker = (qs.get("ticker", ["IHSG"])[0] or "IHSG").strip()
            range_key = (qs.get("range", ["1y"])[0] or "1y").strip()
            force_refresh = (qs.get("refresh", ["0"])[0] or "0").strip() == "1"
            try:
                st_period = int(float(qs.get("st_period", ["10"])[0] or 10))
                st_mult = float(qs.get("st_mult", ["3.0"])[0] or 3.0)
                cma_type = (qs.get("cma_type", ["EMA"])[0] or "EMA").strip().upper()
                cma_period = int(float(qs.get("cma_period", ["100"])[0] or 100))
                result = _analyze_one(
                    ticker,
                    range_key,
                    force_refresh=force_refresh,
                    st_period=st_period,
                    st_mult=st_mult,
                    cma_type=cma_type,
                    cma_period=cma_period,
                )
                self._send_json(result)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
            return

        if path == "/api/screener":
            range_key = (qs.get("range", ["6mo"])[0] or "6mo").strip()
            sector_filter = (qs.get("sector", ["ALL"])[0] or "ALL").strip()
            targets = [
                p for p in IDX_PRESETS
                if sector_filter == "ALL" or p["sector"].lower() == sector_filter.lower()
            ]
            # Prioritaskan batch TradingView Scanner Indonesia (1 request untuk semua saham)
            tv_map = fetch_tv_batch([p["ticker"] for p in targets])
            rows: List[Dict[str, Any]] = []
            fallback_targets: List[Dict[str, Any]] = []

            for p in targets:
                tv_row = tv_map.get(p["ticker"])
                if tv_row and tv_row.get("close"):
                    rows.append(_screener_from_tv(p, tv_row))
                else:
                    fallback_targets.append(p)

            if fallback_targets:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    futures = [pool.submit(_screener_item, p, range_key) for p in fallback_targets]
                    for fut in as_completed(futures):
                        try:
                            rows.append(fut.result())
                        except Exception:
                            pass

            rows.sort(key=lambda r: r["score"], reverse=True)
            tv_count = sum(1 for r in rows if r["source"] == "tradingview")
            yf_count = sum(1 for r in rows if r["source"] == "yahoo_finance")
            if tv_count > 0:
                src_summary = "tradingview"
            elif yf_count > 0:
                src_summary = "yahoo_finance"
            else:
                src_summary = "simulated"

            self._send_json({
                "range": range_key,
                "sector": sector_filter,
                "count": len(rows),
                "source_summary": src_summary,
                "items": rows,
            })
            return

        # Static files
        if path == "/" or path == "/index.html":
            self._serve_file(WEB_DIR / "index.html")
            return

        rel = path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if str(target).startswith(str(WEB_DIR.resolve())) and target.is_file():
            self._serve_file(target)
            return

        self.send_error(404, "Endpoint tidak ditemukan")


def _prewarm_top45() -> None:
    """Isi cache Top 45 bluechip di background saat server start agar Screener instan (<0.5s)."""
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for p in IDX_PRESETS[:45]:
                pool.submit(fetch_idx_candles, p["ticker"], "1y")
    except Exception:
        pass


def main() -> None:
    env_port = os.environ.get("PORT")
    default_host = "0.0.0.0" if env_port else "127.0.0.1"
    default_port = int(env_port) if env_port else 8080

    parser = argparse.ArgumentParser(description="IDX Stock Technical Analyzer Web Server")
    parser.add_argument("--host", default=default_host, help="Host bind (default: 0.0.0.0 di cloud, 127.0.0.1 lokal)")
    parser.add_argument("--port", type=int, default=default_port, help="Port server (default: env PORT atau 8080)")
    args = parser.parse_args()

    # Pre-warm cache Top 45 di cloud agar Screener pertama kali langsung ngebut
    if env_port:
        threading.Thread(target=_prewarm_top45, daemon=True).start()

    server = ThreadingHTTPServer((args.host, args.port), StockAnalyzerHandler)
    print(f"IDX Stock Analyzer berjalan di http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
