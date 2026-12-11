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
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engine.data_fetcher import IDX_PRESETS, fetch_idx_candles
from engine.indicators import analyze_ohlcv
from engine.tradingview_scanner import fetch_tv_batch, fetch_tv_quote

WEB_DIR = Path(__file__).resolve().parent / "web"


def _analyze_one(ticker: str, range_key: str) -> Dict[str, Any]:
    raw = fetch_idx_candles(ticker, range_key=range_key)
    analysis = analyze_ohlcv(raw["candles"])
    tv = fetch_tv_quote(raw["ticker"])

    source = raw["source"]
    if tv is not None:
        source = "tradingview+yahoo" if raw["source"] == "yahoo_finance" else "tradingview+simulated"

    return {
        "meta": {
            "ticker": raw["ticker"],
            "yahoo_symbol": raw["yahoo_symbol"],
            "tv_symbol": f"IDX:{raw['ticker']}",
            "name": raw["name"],
            "sector": raw["sector"],
            "currency": raw["currency"],
            "exchange": raw["exchange"],
            "source": source,
            "tv_live": tv is not None,
            "range": range_key,
        },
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
    }


def _screener_from_tv(preset: Dict[str, Any], tv: Dict[str, Any]) -> Dict[str, Any]:
    close_p = tv.get("close") or preset.get("base_price", 0)
    atr_v = tv.get("atr") or (close_p * 0.025)
    sup = round(max(50.0, close_p - 1.5 * atr_v), 0)
    res = round(close_p + 2.5 * atr_v, 0)
    return {
        "ticker": preset["ticker"],
        "name": preset["name"],
        "sector": preset["sector"],
        "source": "tradingview",
        "close": close_p,
        "change_pct": tv.get("change_pct") or 0.0,
        "volume": tv.get("volume") or 0,
        "rvol": tv.get("rvol") or 1.0,
        "rsi": tv.get("rsi"),
        "macd_hist": tv.get("macd_hist"),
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
            self._send_json({"status": "ok", "service": "idx-stock-analyzer"})
            return

        if path == "/api/stocks":
            sectors = sorted({p["sector"] for p in IDX_PRESETS})
            self._send_json({"stocks": IDX_PRESETS, "sectors": sectors})
            return

        if path == "/api/analyze":
            ticker = (qs.get("ticker", ["BBCA"])[0] or "BBCA").strip()
            range_key = (qs.get("range", ["1y"])[0] or "1y").strip()
            try:
                result = _analyze_one(ticker, range_key)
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


def main() -> None:
    env_port = os.environ.get("PORT")
    default_host = "0.0.0.0" if env_port else "127.0.0.1"
    default_port = int(env_port) if env_port else 8080

    parser = argparse.ArgumentParser(description="IDX Stock Technical Analyzer Web Server")
    parser.add_argument("--host", default=default_host, help="Host bind (default: 0.0.0.0 di cloud, 127.0.0.1 lokal)")
    parser.add_argument("--port", type=int, default=default_port, help="Port server (default: env PORT atau 8080)")
    args = parser.parse_args()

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
