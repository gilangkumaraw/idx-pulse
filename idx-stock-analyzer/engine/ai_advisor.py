"""
Mesin Chat AI Analis Saham IDX (Hybrid):
1. Jika GEMINI_API_KEY tersedia di environment variable, menggunakan Gemini 2.5 Flash
   yang dibekali data teknikal LIVE dari mesin kita (harga, SuperTrend, RSI, MACD, S/R, Risk Plan).
2. Jika GEMINI_API_KEY belum dipasang (atau kuota habis), otomatis memakai
   Analis Teknikal Lokal berbasis data LIVE sehingga chat tetap 100% berfungsi gratis!
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
from typing import Any, Dict, List, Optional
import requests

from engine.data_fetcher import IDX_PRESETS, PRESET_MAP, fetch_idx_candles
from engine.indicators import analyze_ohlcv

# Kata umum Bahasa Indonesia/Inggris yang kebetulan mirip kode saham 4 huruf di BEI
_STOPWORD_TICKERS = {
    "DATA", "BISA", "LAGI", "SAMA", "MAIN", "MASA", "JAYA", "SATU", "BAIK",
    "AREA", "BELI", "JUAL", "NAIK", "CASH", "FAST", "INFO", "SAFE", "GOLD",
    "REAL", "LINK", "LIFE", "MINT", "NOTE", "PLAY", "PLUS", "ZONE", "BANK",
    "AUTO", "HERO", "TIME", "PLAN", "STAR", "NICE", "STOP", "LOSS", "HOLD",
    "LONG", "BULL", "BEAR", "HIGH", "RISK", "CHAT", "HARI", "KALO", "MAU",
    "DARI", "YANG", "BUAT", "KAYA", "GANA", "PAKE", "AGAR", "BIAR", "SINI",
    "SITU", "MANA", "APAK", "TAPI", "BAGA", "CARI", "CEK", "COBA", "TOKO",
    "KOTA", "BUMI", "GOTO", "BREN", "ANTM", "ADRO",  # yang penting tetap bisa terdeteksi via rule di bawah
}
# Saham populer yang tetap harus dikenali meski ditulis huruf kecil
_ALWAYS_ALLOW_LOWER = {
    "BBCA", "BBRI", "BMRI", "BBNI", "TLKM", "ASII", "BUMI", "GOTO", "BREN",
    "ANTM", "ADRO", "PTBA", "PGAS", "UNVR", "ICBP", "INDF", "KLBF", "AMMN",
    "MDKA", "BRIS", "ISAT", "EXCL", "INCO", "MEDC", "AKRA", "PANI", "CUAN",
    "BRPT", "TPIA", "ARTO", "DCII", "SMGR", "CPIN", "DEWA", "ENRG", "HRUM",
    "ITMG", "UNTR", "MAPI", "ACES", "JSMR", "MYOR", "SILO", "MIKA", "TOWR",
    "TBIG", "EMTK", "BUKA", "SCMA", "MNCN", "BSDE", "CTRA", "PWON", "SMRA",
}

_DISCLAIMER = (
    "\n\n_Catatan: Analisis ini dihasilkan berdasarkan indikator teknikal untuk tujuan edukasi & riset, "
    "bukan nasihat investasi atau ajakan membeli/menjual saham._"
)


def extract_tickers(message: str, current_ticker: str = "IHSG") -> List[str]:
    """Mendeteksi kode saham BEI yang disebut user dalam pesan (hindari kata umum seperti 'Halo')."""
    found: List[str] = []
    # Tangkap pasangan opsional kata 'saham ' / '$' / 'IDX:' sebelum kode 4 huruf
    for m in re.finditer(r"(?:(saham\s+|\$|IDX:))?([A-Za-z]{4})\b", message, flags=re.IGNORECASE):
        prefix = m.group(1)
        tok = m.group(2)
        up = tok.upper()
        if up not in PRESET_MAP:
            continue
        is_all_caps = tok.isupper() and len(tok) == 4
        if prefix or up in _ALWAYS_ALLOW_LOWER or (is_all_caps and up not in _STOPWORD_TICKERS):
            if up not in found:
                found.append(up)

    if not found and current_ticker:
        clean = current_ticker.strip().upper().replace(".JK", "")
        if clean in ("^JKSE", "JKSE"):
            clean = "IHSG"
        if clean in PRESET_MAP:
            found.append(clean)
    return found[:3]


def _is_recommendation_query(message: str) -> bool:
    low = message.lower()
    keywords = [
        "saham apa", "rekomendasi", "sinyal buy", "yang bagus", "lagi bagus",
        "yang naik", "cari saham", "pilihan saham", "saham menarik", "buy hari ini",
        "screener", "top saham", "bullish",
    ]
    return any(k in low for k in keywords)


def _fetch_stock_snapshot(ticker: str, range_key: str = "1y") -> Optional[Dict[str, Any]]:
    try:
        raw = fetch_idx_candles(ticker, range_key=range_key)
        analysis = analyze_ohlcv(raw["candles"])
        s = analysis["summary"]
        lq = raw.get("live_quote")
        price = lq["price"] if (lq and lq.get("price")) else s["close"]
        chg_pct = lq["change_pct"] if (lq and lq.get("change_pct") is not None) else s["change_pct"]
        return {
            "ticker": raw["ticker"],
            "name": raw["name"],
            "sector": raw["sector"],
            "source": raw["source"],
            "price": price,
            "change_pct": chg_pct,
            "trend": s["trend"],
            "signal": s["signal"],
            "signal_id": s["signal_id"],
            "score": s["score"],
            "rsi": s["rsi"],
            "macd": s["macd"],
            "macd_signal": s["macd_signal"],
            "macd_hist": s["macd_hist"],
            "supertrend_dir": s.get("supertrend_dir"),
            "supertrend_val": s.get("supertrend_val"),
            "adx": s.get("adx"),
            "rvol": s["rvol"],
            "ema20": s["ema20"],
            "sma50": s["sma50"],
            "sma200": s["sma200"],
            "support": analysis["support_resistance"]["support"],
            "resistance": analysis["support_resistance"]["resistance"],
            "risk_plan": analysis["risk_plan"],
            "reasons": analysis["reasons"][:4],
        }
    except Exception:
        return None


def _scan_top_bullish(limit: int = 20) -> List[Dict[str, Any]]:
    targets = IDX_PRESETS[:limit]
    rows: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_fetch_stock_snapshot, p["ticker"], "6mo") for p in targets]
        for f in as_completed(futs):
            res = f.result()
            if res:
                rows.append(res)
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows[:5]


def _format_snapshot_for_prompt(snap: Dict[str, Any]) -> str:
    rp = snap["risk_plan"]
    sup_str = ", ".join(f"Rp {x:,.0f}" for x in snap["support"][:2]) or "-"
    res_str = ", ".join(f"Rp {x:,.0f}" for x in snap["resistance"][:2]) or "-"
    reasons_str = "; ".join(r["detail"] for r in snap["reasons"])
    return (
        f"Emiten: {snap['ticker']} ({snap['name']}, Sektor: {snap['sector']})\n"
        f"- Harga: Rp {snap['price']:,.0f} ({snap['change_pct']:+.2f}%)\n"
        f"- Tren: {snap['trend']} | Sinyal: {snap['signal']} (Skor {snap['score']}/100)\n"
        f"- SuperTrend(10,3): {snap['supertrend_dir']} (Level: Rp {snap['supertrend_val'] or 0:,.0f})\n"
        f"- RSI(14): {snap['rsi']} | MACD Hist: {snap['macd_hist']} | ADX(14): {snap['adx']} | RVOL: {snap['rvol']}x\n"
        f"- EMA20: {snap['ema20']} | SMA50: {snap['sma50']} | SMA200: {snap['sma200']}\n"
        f"- Support: {sup_str} | Resistance: {res_str}\n"
        f"- Rencana Risiko (ATR): Entry Rp {rp['entry']:,.0f}, Stop Loss Rp {rp['stop_loss']:,.0f} ({rp['stop_loss_pct']}%), "
        f"TP1 Rp {rp['tp1']:,.0f} (+{rp['tp1_pct']}%), TP2 Rp {rp['tp2']:,.0f} (+{rp['tp2_pct']}%), R:R 1:{rp['risk_reward']}\n"
        f"- Catatan Indikator: {reasons_str}"
    )


def _call_gemini(
    api_key: str,
    message: str,
    context_text: str,
    history: List[Dict[str, str]],
) -> tuple[Optional[str], Optional[str]]:
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    models = [m for m in [env_model, "gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"] if m]
    # Deduplicate preserving order
    seen_m = set()
    model_list = [m for m in models if not (m in seen_m or seen_m.add(m))]

    system_prompt = (
        "Kamu adalah IDX Pulse AI, asisten analis teknikal saham Indonesia (BEI/IDX) yang ramah, cerdas, santai, "
        "objektif, dan selalu menjawab dalam Bahasa Indonesia yang mudah dipahami.\n"
        "Aturan:\n"
        "1. Jawab pertanyaan user secara langsung dan natural sesuai topik yang ditanyakan (boleh edukasi indikator, strategi, curhat nyangkut, atau analisis saham).\n"
        "2. Jika membahas harga/indikator saham, gunakan data teknikal LIVE berikut; jangan mengarang angka.\n"
        "3. Format jawaban rapi dengan poin singkat & angka penting yang di-bold. Akhiri dengan 1 kalimat singkat bahwa ini edukasi/riset, bukan ajakan transaksi.\n\n"
        f"=== DATA PASAR LIVE IDX ===\n{context_text}\n=== AKHIR DATA ==="
    )

    contents: List[Dict[str, Any]] = []
    for turn in (history or [])[-6:]:
        role = "model" if turn.get("role") == "model" else "user"
        txt = str(turn.get("text") or "").strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt[:1200]}]})
    contents.append({"role": "user", "parts": [{"text": message[:1500]}]})

    last_err: Optional[str] = None
    for model in model_list:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        gen_cfg: Dict[str, Any] = {
            "temperature": 0.55,
            "maxOutputTokens": 2048,
        }
        # Matikan thinkingBudget di Gemini 2.5 agar cepat & tidak memotong jawaban di tengah kalimat
        if "2.5" in model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

        req_payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        try:
            resp = requests.post(
                url,
                params={"key": api_key},
                json=req_payload,
                headers={"Content-Type": "application/json"},
                timeout=22,
            )
            if resp.status_code != 200:
                last_err = f"{model}: HTTP {resp.status_code} - {resp.text[:160]}"
                continue
            data = resp.json()
            cands = data.get("candidates") or []
            if not cands:
                last_err = f"{model}: empty candidates"
                continue
            parts = cands[0].get("content", {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if text:
                return text, None
            last_err = f"{model}: empty text"
        except Exception as exc:
            last_err = f"{model}: {exc}"
    return None, last_err


def _build_local_reply(
    message: str,
    snapshots: List[Dict[str, Any]],
    top_bullish: List[Dict[str, Any]],
) -> str:
    low = message.lower()

    if top_bullish:
        lines = ["**Top Saham IDX dengan Skor Teknikal Terkuat Saat Ini (Bluechip):**\n"]
        for i, s in enumerate(top_bullish, 1):
            lines.append(
                f"{i}. **{s['ticker']}** (Rp {s['price']:,.0f}, {s['change_pct']:+.2f}%) — "
                f"Sinyal **{s['signal']}** (Skor {s['score']}), SuperTrend **{s['supertrend_dir']}**, "
                f"RSI {s['rsi']}, Support Rp {s['support'][0] if s['support'] else 0:,.0f}"
            )
        lines.append("\nKlik atau ketik kode salah satu saham di atas (mis. *\"Rencana entry BBCA\"*) untuk detail Stop Loss & Target Profitnya.")
        return "\n".join(lines) + _DISCLAIMER

    if len(snapshots) >= 2:
        a, b = snapshots[0], snapshots[1]
        winner = a if a["score"] >= b["score"] else b
        lines = [
            f"**Perbandingan Teknikal: {a['ticker']} vs {b['ticker']}**\n",
            f"- **{a['ticker']}**: Rp {a['price']:,.0f} ({a['change_pct']:+.2f}%) | Tren **{a['trend']}** | Skor **{a['score']} ({a['signal']})** | SuperTrend **{a['supertrend_dir']}** | RSI {a['rsi']} | R:R 1:{a['risk_plan']['risk_reward']}",
            f"- **{b['ticker']}**: Rp {b['price']:,.0f} ({b['change_pct']:+.2f}%) | Tren **{b['trend']}** | Skor **{b['score']} ({b['signal']})** | SuperTrend **{b['supertrend_dir']}** | RSI {b['rsi']} | R:R 1:{b['risk_plan']['risk_reward']}",
            f"\n**Kesimpulan Singkat:** Secara skor teknikal saat ini, **{winner['ticker']}** lebih unggul (skor {winner['score']} vs {(b if winner is a else a)['score']}). "
            f"Perhatikan area support terdekat sebelum masuk agar rasio Risk:Reward tetap sehat.",
        ]
        return "\n".join(lines) + _DISCLAIMER

    if not snapshots:
        return (
            "Saya belum menemukan kode saham BEI yang Anda maksud. Coba sebutkan kode 4 huruf saham IDX "
            "(mis. **BBCA**, **BBRI**, **BUMI**, **TLKM**, **ANTM**) atau tanya *\"Saham apa yang lagi sinyal BUY?\"*."
        )

    s = snapshots[0]
    rp = s["risk_plan"]
    sup1 = f"Rp {s['support'][0]:,.0f}" if s["support"] else "-"
    res1 = f"Rp {s['resistance'][0]:,.0f}" if s["resistance"] else "-"

    # Jika user khusus tanya entry / SL / TP
    if any(k in low for k in ("entry", "masuk", "stop loss", "sl", "tp", "target", "beli di berapa")):
        return (
            f"**Rencana Trading & Manajemen Risiko {s['ticker']}** (Harga: **Rp {s['price']:,.0f}**)\n\n"
            f"- **Status Sinyal:** **{s['signal']}** (Skor {s['score']}/100, Tren: {s['trend']}, SuperTrend: **{s['supertrend_dir']}**)\n"
            f"- **Area Entry / Pantau:** sekitar **Rp {rp['entry']:,.0f}** (atau tunggu *pullback* dekat Support S1 **{sup1}**)\n"
            f"- **Stop Loss (ATR/Support):** **Rp {rp['stop_loss']:,.0f}** ({rp['stop_loss_pct']}%)\n"
            f"- **Target Profit 1 (TP1):** **Rp {rp['tp1']:,.0f}** (+{rp['tp1_pct']}%)\n"
            f"- **Target Profit 2 (TP2):** **Rp {rp['tp2']:,.0f}** (+{rp['tp2_pct']}%)\n"
            f"- **Rasio Risk : Reward:** **1 : {rp['risk_reward']}** | Resistance terdekat: **{res1}**\n\n"
            f"Gunakan **Kalkulator Lot** di sidebar kanan untuk menghitung jumlah lot sesuai modal & batas risiko Anda."
            + _DISCLAIMER
        )

    # Analisis lengkap default
    top_reasons = "\n".join(f"  • {r['detail']}" for r in s["reasons"][:3])
    return (
        f"**Analisis Teknikal {s['ticker']} ({s['name']})**\n\n"
        f"- **Harga Terakhir:** **Rp {s['price']:,.0f}** ({s['change_pct']:+.2f}%) | RVOL: {s['rvol']}x\n"
        f"- **Tren & Sinyal:** **{s['trend']}** — Sinyal **{s['signal']}** (Skor **{s['score']}/100**)\n"
        f"- **Indikator Kunci:** SuperTrend **{s['supertrend_dir']}** (Rp {s['supertrend_val'] or 0:,.0f}), "
        f"RSI(14) **{s['rsi']}**, ADX **{s['adx']}**\n"
        f"- **Level Penting:** Support **{sup1}** | Resistance **{res1}**\n"
        f"- **Rencana Risiko:** Entry Rp {rp['entry']:,.0f} | SL **Rp {rp['stop_loss']:,.0f}** ({rp['stop_loss_pct']}%) | "
        f"TP1 **Rp {rp['tp1']:,.0f}** | TP2 **Rp {rp['tp2']:,.0f}**\n\n"
        f"**Sorotan Indikator:**\n{top_reasons}"
        + _DISCLAIMER
    )


def answer_stock_question(
    message: str,
    current_ticker: str = "BBCA",
    range_key: str = "1y",
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Menjawab pertanyaan saham user menggunakan Gemini AI (jika ada key) atau Analis Lokal Live."""
    msg = (message or "").strip()
    if not msg:
        return {"reply": "Silakan ketik pertanyaan Anda tentang saham Indonesia (mis. *\"Gimana BBCA sekarang?\"*).", "mode": "local_analyst", "tickers": []}

    is_rec = _is_recommendation_query(msg)
    tickers = extract_tickers(msg, current_ticker=current_ticker)

    snapshots: List[Dict[str, Any]] = []
    top_bullish: List[Dict[str, Any]] = []

    if is_rec:
        top_bullish = _scan_top_bullish(limit=20)
        context_blocks = [_format_snapshot_for_prompt(s) for s in top_bullish]
    else:
        for tk in tickers:
            snap = _fetch_stock_snapshot(tk, range_key=range_key if range_key in ("1y", "6mo", "3mo") else "1y")
            if snap:
                snapshots.append(snap)
        context_blocks = [_format_snapshot_for_prompt(s) for s in snapshots]

    context_text = "\n\n".join(context_blocks) if context_blocks else "Tidak ada data saham spesifik yang ditemukan."

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_err: Optional[str] = None
    if api_key:
        gemini_reply, gemini_err = _call_gemini(api_key, msg, context_text, history or [])
        if gemini_reply:
            return {
                "reply": gemini_reply,
                "mode": "gemini",
                "tickers": [s["ticker"] for s in (snapshots or top_bullish)],
            }

    local_reply = _build_local_reply(msg, snapshots, top_bullish)
    return {
        "reply": local_reply,
        "mode": "local_analyst",
        "gemini_error": gemini_err,
        "tickers": [s["ticker"] for s in (snapshots or top_bullish)],
    }
