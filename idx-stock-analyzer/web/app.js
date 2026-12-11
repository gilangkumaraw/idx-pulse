/* IDX Pulse — Frontend Dashboard Controller */

const DEFAULT_PINS = ["IHSG", "BBCA", "BBRI", "BMRI", "TLKM", "ASII", "BUMI", "ANTM", "ADRO", "BREN"];

const state = {
  ticker: "IHSG",
  range: "1y",
  chartMode: "custom", // "custom" | "tv"
  theme: "dark",       // "dark" | "light"
  editingPins: false,
  pinnedTickers: [],
  autoRefresh: true,
  countdown: 30,
  timerId: null,
  data: null,
  screenerItems: [],
  screenerLoaded: false,
  allStocksLoaded: false,
  scanToken: 0,
  customRules: [],
  sortKey: "score",
  sortDir: "desc",
  charts: {
    main: null,
    rsi: null,
    macd: null,
    stoch: null,
    adx: null,
  },
};

const fmtIDR = (n) => {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "-";
  return new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(Number(n));
};

const fmtNum = (n, digits = 2) => {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "-";
  return Number(n).toLocaleString("id-ID", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
};

const fmtCompact = (n) => {
  if (!n) return "0";
  if (n >= 1e9) return (n / 1e9).toFixed(2) + "M";
  if (n >= 1e6) return (n / 1e6).toFixed(2) + "Jt";
  if (n >= 1e3) return (n / 1e3).toFixed(1) + "Rb";
  return String(n);
};

function signalClass(sig) {
  if (sig === "STRONG BUY" || sig === "BUY") return "bullish";
  if (sig === "STRONG SELL" || sig === "SELL") return "bearish";
  return "neutral";
}

function showError(msg) {
  const el = document.getElementById("error-banner");
  if (!msg) {
    el.classList.add("hidden");
    el.textContent = "";
  } else {
    el.textContent = msg;
    el.classList.remove("hidden");
  }
}

function updateSourceBadge(source) {
  const badge = document.getElementById("source-badge");
  if (source === "tradingview" || source === "tradingview+yahoo") {
    badge.textContent = "Live: TradingView IDX";
    badge.className = "source-badge live";
  } else if (source === "tradingview+simulated") {
    badge.textContent = "Live TV + Simulasi Candle";
    badge.className = "source-badge live";
  } else if (source === "yahoo_finance") {
    badge.textContent = "Live: Yahoo Finance (.JK)";
    badge.className = "source-badge live";
  } else {
    badge.textContent = "Mode Simulasi (Offline)";
    badge.className = "source-badge sim";
  }
}

const fmtTrillion = (n) => {
  if (!n || Number.isNaN(Number(n))) return "-";
  const v = Number(n);
  if (v >= 1e12) return `Rp ${(v / 1e12).toFixed(2)} T`;
  if (v >= 1e9) return `Rp ${(v / 1e9).toFixed(1)} M`;
  return `Rp ${fmtIDR(v)}`;
};

function ratingColorClass(label) {
  if (label === "STRONG BUY" || label === "BUY") return "text-emerald";
  if (label === "STRONG SELL" || label === "SELL") return "text-rose";
  return "text-amber";
}

async function loadAnalysis(ticker, range, forceRefresh = false) {
  const cleaned = ticker.toUpperCase().replace(/\.JK$/i, "");
  state.ticker = cleaned === "^JKSE" || cleaned === "JKSE" ? "IHSG" : cleaned;
  state.range = range;
  document.getElementById("ticker-input").value = state.ticker;

  renderPinnedChips();
  document.querySelectorAll(".range-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.range === state.range);
  });

  showError("");
  try {
    const refreshParam = forceRefresh ? "&refresh=1" : "";
    const stPeriod = document.getElementById("inp-st-period")?.value || 10;
    const stMult = document.getElementById("inp-st-mult")?.value || 3;
    const cmaType = document.getElementById("inp-cma-type")?.value || "EMA";
    const cmaPeriod = document.getElementById("inp-cma-period")?.value || 100;
    const res = await fetch(
      `/api/analyze?ticker=${encodeURIComponent(state.ticker)}&range=${encodeURIComponent(state.range)}&st_period=${encodeURIComponent(stPeriod)}&st_mult=${encodeURIComponent(stMult)}&cma_type=${encodeURIComponent(cmaType)}&cma_period=${encodeURIComponent(cmaPeriod)}${refreshParam}`
    );
    const json = await res.json();
    if (!res.ok || json.error) {
      throw new Error(json.error || "Gagal mengambil data saham.");
    }
    state.data = json;
    state.countdown = 30;
    renderAnalysis(json, forceRefresh);
  } catch (err) {
    showError(`Error: ${err.message}`);
  }
}

function updateMarketStatus(ms) {
  if (!ms) return;
  const badge = document.getElementById("market-status-badge");
  badge.textContent = `● ${ms.label}`;
  badge.title = `Jam BEI: ${ms.wib_time}`;
  badge.className = `market-badge ${ms.is_open ? "open" : ms.session === "break" ? "break" : "closed"}`;
}

function renderAnalysis(data, isSilentRefresh = false) {
  const { meta, summary, support_resistance, reasons, risk_plan, tradingview, live_quote, market_status, local_consensus } = data;
  updateSourceBadge(meta.source);
  updateMarketStatus(market_status);

  document.getElementById("stock-ticker").textContent = meta.ticker;
  document.getElementById("stock-name").textContent = `${meta.name} (${meta.tv_symbol || meta.yahoo_symbol})`;
  document.getElementById("stock-sector").textContent = meta.sector;
  document.getElementById("stock-trend").textContent = summary.trend;

  // Prioritas harga paling segar: TradingView live -> Yahoo regularMarketPrice -> candle terakhir
  let liveClose = summary.close;
  let liveChg = summary.change;
  let liveChgPct = summary.change_pct;
  if (tradingview && tradingview.close) {
    liveClose = tradingview.close;
    liveChg = tradingview.change !== null ? tradingview.change : summary.change;
    liveChgPct = tradingview.change_pct !== null ? tradingview.change_pct : summary.change_pct;
  } else if (live_quote && live_quote.price) {
    liveClose = live_quote.price;
    liveChg = live_quote.change;
    liveChgPct = live_quote.change_pct;
  }
  document.getElementById("stock-price").textContent = fmtIDR(liveClose);
  const curEl = document.getElementById("price-currency");
  if (curEl) curEl.textContent = meta.is_index ? "Poin" : "Rp";

  const chgEl = document.getElementById("stock-change");
  const sign = liveChg >= 0 ? "+" : "";
  chgEl.textContent = `${sign}${fmtIDR(liveChg)} (${sign}${fmtNum(liveChgPct, 2)}%)`;
  chgEl.className = `price-change mono ${liveChg >= 0 ? "text-emerald" : "text-rose"}`;

  // Panel Konsensus & Valuasi (TradingView live, atau fallback konsensus lokal bila scanner TV diblokir cloud)
  const tvPill = document.getElementById("tv-status-pill");
  const tvAll = document.getElementById("tv-rec-all");
  const tvMa = document.getElementById("tv-rec-ma");
  const tvOsc = document.getElementById("tv-rec-osc");
  if (tradingview) {
    tvPill.textContent = tradingview.tv_symbol || `IDX:${meta.ticker}`;
    tvPill.className = "pill-emerald";
    tvAll.textContent = tradingview.recommend_label || "-";
    tvAll.className = `mono ${ratingColorClass(tradingview.recommend_label)}`;
    tvMa.textContent = tradingview.recommend_ma_label || "-";
    tvMa.className = `mono ${ratingColorClass(tradingview.recommend_ma_label)}`;
    tvOsc.textContent = tradingview.recommend_osc_label || "-";
    tvOsc.className = `mono ${ratingColorClass(tradingview.recommend_osc_label)}`;
    document.getElementById("tv-per").textContent = tradingview.per !== null ? `${fmtNum(tradingview.per, 2)}x` : "-";
    document.getElementById("tv-pbv").textContent = tradingview.pbv !== null ? `${fmtNum(tradingview.pbv, 2)}x` : "-";
    document.getElementById("tv-mcap").textContent = fmtTrillion(tradingview.market_cap);
  } else if (local_consensus) {
    tvPill.textContent = "Mesin IDX Pulse";
    tvPill.className = "pill-muted";
    tvAll.textContent = local_consensus.overall;
    tvAll.className = `mono ${ratingColorClass(local_consensus.overall)}`;
    tvMa.textContent = local_consensus.ma;
    tvMa.className = `mono ${ratingColorClass(local_consensus.ma)}`;
    tvOsc.textContent = local_consensus.osc;
    tvOsc.className = `mono ${ratingColorClass(local_consensus.osc)}`;
    document.getElementById("tv-per").textContent = "-";
    document.getElementById("tv-pbv").textContent = "-";
    document.getElementById("tv-mcap").textContent = "-";
  }

  document.getElementById("stat-volume").textContent = `${fmtCompact(summary.volume)} (${fmtNum(summary.rvol, 2)}x)`;
  document.getElementById("stat-range").textContent = `Rp ${fmtIDR(summary.period_low)} - ${fmtIDR(summary.period_high)}`;
  document.getElementById("stat-atr").textContent = `Rp ${fmtIDR(summary.atr)} (${fmtNum(summary.atr_pct, 2)}%)`;

  const sigBadge = document.getElementById("signal-badge");
  sigBadge.textContent = summary.signal;
  sigBadge.className = `signal-badge ${signalClass(summary.signal)}`;
  document.getElementById("signal-score").textContent = `Skor: ${summary.score > 0 ? "+" : ""}${summary.score} / 100`;
  document.getElementById("signal-id-label").textContent = summary.signal_id;

  // Gauge (-100..+100 -> 0%..100%)
  const pct = Math.max(0, Math.min(100, ((summary.score + 100) / 200) * 100));
  document.getElementById("gauge-marker").style.left = `${pct}%`;

  // Mini metrics
  document.getElementById("m-rsi").textContent = summary.rsi !== null ? fmtNum(summary.rsi, 1) : "-";
  document.getElementById("m-stoch").textContent =
    summary.stoch_k !== null ? `${fmtNum(summary.stoch_k, 0)} / ${fmtNum(summary.stoch_d, 0)}` : "-";
  document.getElementById("m-ema20").textContent = summary.ema20 ? `Rp ${fmtIDR(summary.ema20)}` : "-";
  document.getElementById("m-sma50").textContent = summary.sma50 ? `Rp ${fmtIDR(summary.sma50)}` : "-";
  const stEl = document.getElementById("m-supertrend");
  if (stEl) {
    stEl.textContent = summary.supertrend_dir || "-";
    stEl.className = `mono ${summary.supertrend_dir === "BULLISH" ? "text-emerald" : summary.supertrend_dir === "BEARISH" ? "text-rose" : "text-amber"}`;
  }
  const adxEl = document.getElementById("m-adx");
  if (adxEl) adxEl.textContent = summary.adx !== null && summary.adx !== undefined ? fmtNum(summary.adx, 1) : "-";
  const cmaLbl = document.getElementById("cma-toggle-label");
  if (cmaLbl && summary.custom_ma_label) cmaLbl.textContent = summary.custom_ma_label;

  document.getElementById("rsi-live-val").textContent = summary.rsi !== null ? `RSI: ${fmtNum(summary.rsi, 2)}` : "-";
  document.getElementById("macd-live-val").textContent =
    summary.macd !== null ? `MACD: ${fmtNum(summary.macd, 2)} | Sig: ${fmtNum(summary.macd_signal, 2)}` : "-";
  const stochBadge = document.getElementById("stoch-live-val");
  if (stochBadge) {
    stochBadge.textContent = summary.stoch_k !== null ? `%K: ${fmtNum(summary.stoch_k, 1)} | %D: ${fmtNum(summary.stoch_d, 1)}` : "-";
  }
  const adxBadge = document.getElementById("adx-live-val");
  if (adxBadge) {
    adxBadge.textContent = summary.adx !== null && summary.adx !== undefined ? `ADX: ${fmtNum(summary.adx, 1)}` : "-";
  }
  document.getElementById("chart-subtitle").textContent =
    `${meta.range_label || meta.interval} • ${data.candles.length} candle • Update ${meta.last_updated_wib || ""}`;

  // Support & Resistance
  const resList = document.getElementById("resistance-list");
  resList.innerHTML = (support_resistance.resistance || []).length
    ? support_resistance.resistance
        .map((lv, i) => `<li><span>R${i + 1}</span><strong>Rp ${fmtIDR(lv)}</strong></li>`)
        .join("")
    : `<li><span class="small-muted">Belum terdeteksi</span></li>`;

  const supList = document.getElementById("support-list");
  supList.innerHTML = (support_resistance.support || []).length
    ? support_resistance.support
        .map((lv, i) => `<li><span>S${i + 1}</span><strong>Rp ${fmtIDR(lv)}</strong></li>`)
        .join("")
    : `<li><span class="small-muted">Belum terdeteksi</span></li>`;

  // Risk Plan
  document.getElementById("rr-badge").textContent = `R:R 1 : ${fmtNum(risk_plan.risk_reward, 2)}`;
  document.getElementById("rk-entry").textContent = `Rp ${fmtIDR(risk_plan.entry)}`;
  document.getElementById("rk-sl").textContent = `Rp ${fmtIDR(risk_plan.stop_loss)} (${fmtNum(risk_plan.stop_loss_pct, 2)}%)`;
  document.getElementById("rk-tp1").textContent = `Rp ${fmtIDR(risk_plan.tp1)} (+${fmtNum(risk_plan.tp1_pct, 2)}%)`;
  document.getElementById("rk-tp2").textContent = `Rp ${fmtIDR(risk_plan.tp2)} (+${fmtNum(risk_plan.tp2_pct, 2)}%)`;
  recalcLot();

  // Reasons
  const reasonsEl = document.getElementById("reasons-list");
  reasonsEl.innerHTML = reasons
    .map(
      (r) => `
      <li class="reason-item ${r.bias}">
        <div class="reason-head">
          <span>${r.indicator}</span>
          <span class="${r.bias === "bullish" ? "text-emerald" : r.bias === "bearish" ? "text-rose" : "text-amber"}">${r.bias.toUpperCase()}</span>
        </div>
        <div>${r.detail}</div>
      </li>`
    )
    .join("");

  if (state.chartMode === "tv") {
    if (!isSilentRefresh) {
      renderTradingViewWidget(meta.tv_symbol || `IDX:${meta.ticker}`);
    }
  } else {
    renderCharts(data);
  }
}

function getTvInterval(rangeKey) {
  if (rangeKey === "1d") return "5";
  if (rangeKey === "5d") return "15";
  if (rangeKey === "1mo") return "60";
  return "D";
}

function renderTradingViewWidget(tvSymbol) {
  const tvBox = document.getElementById("tv-widget-container");
  tvBox.innerHTML = `<div id="tv-inner-widget" style="width:100%;height:100%;"></div>`;
  if (typeof window.TradingView === "undefined") {
    tvBox.innerHTML = `<div class="loading-cell">Widget TradingView memerlukan koneksi internet (s3.tradingview.com). Silakan kembali ke <strong>Grafik Custom</strong>.</div>`;
    return;
  }
  const isLight = state.theme === "light";
  new window.TradingView.widget({
    autosize: true,
    symbol: tvSymbol,
    interval: getTvInterval(state.range),
    timezone: "Asia/Jakarta",
    theme: isLight ? "light" : "dark",
    style: "1",
    locale: "id",
    toolbar_bg: isLight ? "#f1f5f9" : "#0b1220",
    enable_publishing: false,
    allow_symbol_change: true,
    withdateranges: true,
    hide_side_toolbar: false,
    studies: ["MASimple@tv-basicstudies", "RSI@tv-basicstudies", "MACD@tv-basicstudies"],
    container_id: "tv-inner-widget",
  });
}

function setChartMode(mode) {
  state.chartMode = mode;
  document.querySelectorAll(".mode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === mode);
  });
  const mainEl = document.getElementById("main-chart");
  const tvEl = document.getElementById("tv-widget-container");
  const togglesEl = document.getElementById("custom-overlay-toggles");
  const paramsEl = document.getElementById("chart-params-bar");

  if (mode === "tv") {
    mainEl.classList.add("hidden");
    togglesEl.classList.add("hidden");
    if (paramsEl) paramsEl.classList.add("hidden");
    tvEl.classList.remove("hidden");
    const sym = state.data?.meta?.tv_symbol || `IDX:${state.ticker}`;
    renderTradingViewWidget(sym);
  } else {
    tvEl.classList.add("hidden");
    mainEl.classList.remove("hidden");
    togglesEl.classList.remove("hidden");
    if (paramsEl) paramsEl.classList.remove("hidden");
    if (state.data) renderCharts(state.data);
  }
}

function recalcLot() {
  if (!state.data) return;
  const rp = state.data.risk_plan;
  const capital = Number(document.getElementById("calc-capital").value) || 0;
  const riskPct = Number(document.getElementById("calc-risk-pct").value) || 2;
  const riskBudget = capital * (riskPct / 100);
  const riskPerShare = Math.max(1, rp.entry - rp.stop_loss);
  const sharesByRisk = Math.floor(riskBudget / riskPerShare);
  const maxSharesByCapital = Math.floor(capital / Math.max(1, rp.entry));
  const finalShares = Math.min(sharesByRisk, maxSharesByCapital);
  const lots = Math.floor(finalShares / 100); // 1 Lot BEI = 100 lembar
  const positionVal = lots * 100 * rp.entry;
  const estLoss = lots * 100 * riskPerShare;

  document.getElementById("calc-lots").textContent = `${fmtIDR(lots)} Lot`;
  document.getElementById("calc-value").textContent = `Rp ${fmtIDR(positionVal)}`;
  document.getElementById("calc-max-loss").textContent = `Rp ${fmtIDR(estLoss)}`;
}

function destroyCharts() {
  ["main", "rsi", "macd", "stoch", "adx"].forEach((k) => {
    if (state.charts[k]) {
      state.charts[k].remove();
      state.charts[k] = null;
    }
  });
}

function renderCharts(data) {
  destroyCharts();
  const mainEl = document.getElementById("main-chart");
  const rsiEl = document.getElementById("rsi-chart");
  const macdEl = document.getElementById("macd-chart");
  const stochEl = document.getElementById("stoch-chart");
  const adxEl = document.getElementById("adx-chart");
  mainEl.innerHTML = "";
  rsiEl.innerHTML = "";
  macdEl.innerHTML = "";
  if (stochEl) stochEl.innerHTML = "";
  if (adxEl) adxEl.innerHTML = "";

  if (typeof window.LightweightCharts === "undefined") {
    renderCanvasFallback(mainEl, data);
    rsiEl.innerHTML = `<div class="loading-cell">Grafik RSI memerlukan LightweightCharts CDN (online). Nilai RSI saat ini: <strong>${fmtNum(data.summary.rsi, 2)}</strong></div>`;
    macdEl.innerHTML = `<div class="loading-cell">Nilai MACD: <strong>${fmtNum(data.summary.macd, 2)}</strong> | Signal: <strong>${fmtNum(data.summary.macd_signal, 2)}</strong></div>`;
    return;
  }

  const isLight = state.theme === "light";
  const commonOpts = {
    layout: {
      background: { color: isLight ? "#ffffff" : "#0b1220" },
      textColor: isLight ? "#334155" : "#94a3b8",
      fontFamily: "JetBrains Mono, monospace",
      fontSize: 11,
    },
    grid: {
      vertLines: { color: isLight ? "rgba(148, 163, 184, 0.25)" : "rgba(34, 48, 74, 0.45)" },
      horzLines: { color: isLight ? "rgba(148, 163, 184, 0.25)" : "rgba(34, 48, 74, 0.45)" },
    },
    crosshair: { mode: window.LightweightCharts.CrosshairMode.Normal },
    rightPriceScale: { borderColor: isLight ? "#cbd5e1" : "#22304a" },
    timeScale: {
      borderColor: isLight ? "#cbd5e1" : "#22304a",
      timeVisible: Boolean(data.meta?.is_intraday),
      secondsVisible: false,
    },
  };

  // 1. Main Candlestick + Overlays + Volume
  const mainChart = window.LightweightCharts.createChart(mainEl, {
    ...commonOpts,
    width: mainEl.clientWidth,
    height: mainEl.clientHeight,
  });
  state.charts.main = mainChart;

  const candleSeries = mainChart.addCandlestickSeries({
    upColor: "#10b981",
    downColor: "#f43f5e",
    borderVisible: false,
    wickUpColor: "#10b981",
    wickDownColor: "#f43f5e",
  });
  candleSeries.setData(
    data.candles.map((c) => ({
      time: c.time,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }))
  );

  // Volume histogram
  const volSeries = mainChart.addHistogramSeries({
    priceFormat: { type: "volume" },
    priceScaleId: "",
  });
  volSeries.priceScale().applyOptions({
    scaleMargins: { top: 0.82, bottom: 0 },
  });
  volSeries.setData(
    data.candles.map((c) => ({
      time: c.time,
      value: c.volume,
      color: c.close >= c.open ? "rgba(16, 185, 129, 0.28)" : "rgba(244, 63, 94, 0.28)",
    }))
  );

  const times = data.series.time;
  const toLine = (arr) =>
    (arr || [])
      .map((v, i) => (v !== null && v !== undefined ? { time: times[i], value: v } : null))
      .filter(Boolean);

  // Whitespace-preserving line (persis Pine Script style_linebr agar garis tidak menyambung diagonal saat ganti tren)
  const toBrokenLine = (arr) =>
    times.map((t, i) => {
      const v = arr ? arr[i] : null;
      return v !== null && v !== undefined ? { time: t, value: v } : { time: t };
    });

  // SuperTrend gaya Stockbit (garis putus tegas hijau/merah + panah kecil tepat di garis flip + badge SuperTrend)
  if (document.getElementById("toggle-supertrend")?.checked) {
    const stPeriod = document.getElementById("inp-st-period")?.value || 10;
    const stMult = document.getElementById("inp-st-mult")?.value || 3;
    const stVal = data.summary?.supertrend_val;
    const stDir = data.summary?.supertrend_dir;
    const valColor = stDir === "BULLISH" ? "#16a34a" : "#dc2626";
    const showCloud = Boolean(document.getElementById("toggle-st-cloud")?.checked);

    // Floating legend di pojok kiri atas chart
    const legendEl = document.createElement("div");
    legendEl.className = "chart-st-legend";
    legendEl.innerHTML = `<span>SuperTrend (${stPeriod}, ${stMult})</span><strong style="color:${stDir === "BULLISH" ? "#22c55e" : "#ef4444"}">${stVal ? fmtIDR(stVal) : "-"}</strong>`;
    mainEl.appendChild(legendEl);

    // Badge harga 'SuperTrend' di sumbu kanan
    if (stVal) {
      candleSeries.createPriceLine({
        price: stVal,
        color: valColor,
        lineWidth: 1,
        lineStyle: 3,
        axisLabelVisible: true,
        title: "SuperTrend",
      });
    }

    // Garis SuperTrend per segmen + panah kecil hijau/merah di titik flip (persis Stockbit) + opsi cloud
    try {
      const stPrimitive = createSupertrendCloudPrimitive(mainChart, candleSeries, data, showCloud);
      if (typeof candleSeries.attachPrimitive === "function") {
        candleSeries.attachPrimitive(stPrimitive);
      }
    } catch {}
  }
  if (document.getElementById("toggle-vwap")?.checked) {
    const s = mainChart.addLineSeries({ color: "#f472b6", lineWidth: 1.8, lineStyle: 2, priceLineVisible: false, title: "VWAP" });
    s.setData(toLine(data.series.vwap));
  }
  if (document.getElementById("toggle-ichi")?.checked) {
    const tk = mainChart.addLineSeries({ color: "#22d3ee", lineWidth: 1.3, priceLineVisible: false, title: "Tenkan" });
    const kj = mainChart.addLineSeries({ color: "#fb923c", lineWidth: 1.5, priceLineVisible: false, title: "Kijun" });
    const sa = mainChart.addLineSeries({ color: "rgba(16, 185, 129, 0.55)", lineWidth: 1, lineStyle: 2, priceLineVisible: false });
    const sb = mainChart.addLineSeries({ color: "rgba(244, 63, 94, 0.55)", lineWidth: 1, lineStyle: 2, priceLineVisible: false });
    tk.setData(toLine(data.series.ichi_tenkan));
    kj.setData(toLine(data.series.ichi_kijun));
    sa.setData(toLine(data.series.ichi_senkou_a));
    sb.setData(toLine(data.series.ichi_senkou_b));
  }
  if (document.getElementById("toggle-ema9")?.checked) {
    const s = mainChart.addLineSeries({ color: "#a3e635", lineWidth: 1.5, priceLineVisible: false, title: "EMA9" });
    s.setData(toLine(data.series.ema9));
  }
  if (document.getElementById("toggle-ema20").checked) {
    const s = mainChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.8, priceLineVisible: false });
    s.setData(toLine(data.series.ema20));
  }
  if (document.getElementById("toggle-sma50").checked) {
    const s = mainChart.addLineSeries({ color: "#f59e0b", lineWidth: 1.8, priceLineVisible: false });
    s.setData(toLine(data.series.sma50));
  }
  if (document.getElementById("toggle-sma200").checked) {
    const s = mainChart.addLineSeries({ color: "#a78bfa", lineWidth: 1.8, priceLineVisible: false });
    s.setData(toLine(data.series.sma200));
  }
  if (document.getElementById("toggle-cma")?.checked) {
    const s = mainChart.addLineSeries({ color: "#f8fafc", lineWidth: 1.8, priceLineVisible: false, title: data.summary?.custom_ma_label || "MA" });
    s.setData(toLine(data.series.custom_ma));
  }
  if (document.getElementById("toggle-bb").checked) {
    const u = mainChart.addLineSeries({ color: "rgba(148, 163, 184, 0.5)", lineWidth: 1, lineStyle: 2, priceLineVisible: false });
    const l = mainChart.addLineSeries({ color: "rgba(148, 163, 184, 0.5)", lineWidth: 1, lineStyle: 2, priceLineVisible: false });
    u.setData(toLine(data.series.bb_upper));
    l.setData(toLine(data.series.bb_lower));
  }
  if (document.getElementById("toggle-sr").checked) {
    (data.support_resistance.support || []).forEach((lv, i) => {
      candleSeries.createPriceLine({
        price: lv,
        color: "rgba(16, 185, 129, 0.7)",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `S${i + 1}`,
      });
    });
    (data.support_resistance.resistance || []).forEach((lv, i) => {
      candleSeries.createPriceLine({
        price: lv,
        color: "rgba(244, 63, 94, 0.7)",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `R${i + 1}`,
      });
    });
  }
  mainChart.timeScale().fitContent();

  // 2. RSI Sub-chart
  const rsiChart = window.LightweightCharts.createChart(rsiEl, {
    ...commonOpts,
    width: rsiEl.clientWidth,
    height: rsiEl.clientHeight,
  });
  state.charts.rsi = rsiChart;
  const rsiSeries = rsiChart.addLineSeries({ color: "#38bdf8", lineWidth: 2, priceLineVisible: false });
  rsiSeries.setData(toLine(data.series.rsi));
  rsiSeries.createPriceLine({ price: 70, color: "rgba(244, 63, 94, 0.5)", lineWidth: 1, lineStyle: 2, title: "OB" });
  rsiSeries.createPriceLine({ price: 30, color: "rgba(16, 185, 129, 0.5)", lineWidth: 1, lineStyle: 2, title: "OS" });
  rsiChart.timeScale().fitContent();

  // 3. MACD Sub-chart
  const macdChart = window.LightweightCharts.createChart(macdEl, {
    ...commonOpts,
    width: macdEl.clientWidth,
    height: macdEl.clientHeight,
  });
  state.charts.macd = macdChart;
  const histSeries = macdChart.addHistogramSeries({ priceLineVisible: false });
  histSeries.setData(
    times
      .map((t, i) => {
        const v = data.series.macd_hist[i];
        if (v === null || v === undefined) return null;
        return { time: t, value: v, color: v >= 0 ? "rgba(16, 185, 129, 0.65)" : "rgba(244, 63, 94, 0.65)" };
      })
      .filter(Boolean)
  );
  const macdLine = macdChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.6, priceLineVisible: false });
  macdLine.setData(toLine(data.series.macd));
  const sigLine = macdChart.addLineSeries({ color: "#f59e0b", lineWidth: 1.6, priceLineVisible: false });
  sigLine.setData(toLine(data.series.macd_signal));
  macdChart.timeScale().fitContent();

  // 4. Stochastic Sub-chart
  if (stochEl) {
    const stochChart = window.LightweightCharts.createChart(stochEl, {
      ...commonOpts,
      width: stochEl.clientWidth,
      height: stochEl.clientHeight,
    });
    state.charts.stoch = stochChart;
    const kLine = stochChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.7, priceLineVisible: false });
    const dLine = stochChart.addLineSeries({ color: "#f59e0b", lineWidth: 1.5, priceLineVisible: false });
    kLine.setData(toLine(data.series.stoch_k));
    dLine.setData(toLine(data.series.stoch_d));
    kLine.createPriceLine({ price: 80, color: "rgba(244, 63, 94, 0.45)", lineWidth: 1, lineStyle: 2, title: "80" });
    kLine.createPriceLine({ price: 20, color: "rgba(16, 185, 129, 0.45)", lineWidth: 1, lineStyle: 2, title: "20" });
    stochChart.timeScale().fitContent();
  }

  // 5. ADX Sub-chart
  if (adxEl) {
    const adxChart = window.LightweightCharts.createChart(adxEl, {
      ...commonOpts,
      width: adxEl.clientWidth,
      height: adxEl.clientHeight,
    });
    state.charts.adx = adxChart;
    const adxLine = adxChart.addLineSeries({ color: isLight ? "#0f172a" : "#f8fafc", lineWidth: 2, priceLineVisible: false });
    const pdiLine = adxChart.addLineSeries({ color: "rgba(16, 185, 129, 0.7)", lineWidth: 1.3, priceLineVisible: false });
    const mdiLine = adxChart.addLineSeries({ color: "rgba(244, 63, 94, 0.7)", lineWidth: 1.3, priceLineVisible: false });
    adxLine.setData(toLine(data.series.adx));
    pdiLine.setData(toLine(data.series.plus_di));
    mdiLine.setData(toLine(data.series.minus_di));
    adxLine.createPriceLine({ price: 25, color: "rgba(245, 158, 11, 0.55)", lineWidth: 1, lineStyle: 2, title: "25" });
    adxChart.timeScale().fitContent();
  }
}

function createSupertrendCloudPrimitive(chart, series, data, showCloud = false) {
  const candles = data.candles || [];
  const upArr = data.series?.supertrend_up || [];
  const dnArr = data.series?.supertrend_down || [];
  let _chart = chart;
  let _series = series;

  const drawArrow = (ctx, x, y, isUp, color) => {
    ctx.save();
    ctx.fillStyle = color;
    ctx.beginPath();
    if (isUp) {
      // Panah hijau menghadap ke atas tepat di titik mulai garis bullish
      const ay = y - 6;
      ctx.moveTo(x, ay - 6);
      ctx.lineTo(x + 5, ay);
      ctx.lineTo(x + 2, ay);
      ctx.lineTo(x + 2, ay + 5);
      ctx.lineTo(x - 2, ay + 5);
      ctx.lineTo(x - 2, ay);
      ctx.lineTo(x - 5, ay);
    } else {
      // Panah merah menghadap ke bawah tepat di titik mulai garis bearish
      const ay = y + 6;
      ctx.moveTo(x, ay + 6);
      ctx.lineTo(x + 5, ay);
      ctx.lineTo(x + 2, ay);
      ctx.lineTo(x + 2, ay - 5);
      ctx.lineTo(x - 2, ay - 5);
      ctx.lineTo(x - 2, ay);
      ctx.lineTo(x - 5, ay);
    }
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  };

  const drawCloud = (ctx) => {
    const ts = _chart.timeScale();
    const drawRibbon = (stArr, fillColor, lineColor, isUp) => {
      let seg = [];
      let segCount = 0;
      const flush = () => {
        if (seg.length < 1) {
          seg = [];
          return;
        }
        ctx.save();
        if (showCloud && seg.length >= 2) {
          ctx.beginPath();
          ctx.moveTo(seg[0].x, seg[0].yMid);
          for (let k = 1; k < seg.length; k++) {
            ctx.lineTo(seg[k].x, seg[k].yMid);
          }
          for (let k = seg.length - 1; k >= 0; k--) {
            ctx.lineTo(seg[k].x, seg[k].ySt);
          }
          ctx.closePath();
          ctx.fillStyle = fillColor;
          ctx.fill();
        }

        if (seg.length >= 2) {
          ctx.beginPath();
          ctx.moveTo(seg[0].x, seg[0].ySt);
          for (let k = 1; k < seg.length; k++) {
            ctx.lineTo(seg[k].x, seg[k].ySt);
          }
          ctx.strokeStyle = lineColor;
          ctx.lineWidth = 2.4;
          ctx.lineJoin = "round";
          ctx.lineCap = "round";
          ctx.stroke();
        }

        // Gambar panah kecil di awal segmen flip (kecuali bar paling pertama dari history)
        if (seg[0].idx > 10 || segCount > 0) {
          drawArrow(ctx, seg[0].x, seg[0].ySt, isUp, lineColor);
        }
        ctx.restore();
        segCount++;
        seg = [];
      };

      for (let i = 0; i < candles.length; i++) {
        const stVal = stArr[i];
        if (stVal === null || stVal === undefined) {
          flush();
          continue;
        }
        const x = ts.timeToCoordinate(candles[i].time);
        const bodyMid = (candles[i].open + candles[i].close) / 2;
        const yMid = _series.priceToCoordinate(bodyMid);
        const ySt = _series.priceToCoordinate(stVal);
        if (x === null || yMid === null || ySt === null) {
          flush();
          continue;
        }
        seg.push({ idx: i, x, yMid, ySt });
      }
      flush();
    };

    drawRibbon(upArr, "rgba(22, 163, 74, 0.14)", "#16a34a", true);
    drawRibbon(dnArr, "rgba(220, 38, 38, 0.16)", "#dc2626", false);
  };

  const renderer = {
    draw(target) {
      if (typeof target.useMediaCoordinateSpace === "function") {
        target.useMediaCoordinateSpace((scope) => {
          drawCloud(scope.context);
        });
      } else {
        target.useBitmapCoordinateSpace((scope) => {
          scope.context.save();
          scope.context.scale(scope.horizontalPixelRatio, scope.verticalPixelRatio);
          drawCloud(scope.context);
          scope.context.restore();
        });
      }
    },
  };

  const paneView = {
    zOrder() {
      return "bottom";
    },
    renderer() {
      return renderer;
    },
  };

  return {
    attached(param) {
      if (param?.chart) _chart = param.chart;
      if (param?.series) _series = param.series;
    },
    detached() {},
    updateAllViews() {},
    paneViews() {
      return [paneView];
    },
  };
}

function renderCanvasFallback(container, data) {
  const canvas = document.createElement("canvas");
  canvas.width = container.clientWidth || 760;
  canvas.height = container.clientHeight || 420;
  container.appendChild(canvas);
  const ctx = canvas.getContext("2d");
  const candles = data.candles.slice(-90);
  const pad = 42;
  const w = canvas.width - pad * 2;
  const h = canvas.height - pad * 2;
  const minP = Math.min(...candles.map((c) => c.low));
  const maxP = Math.max(...candles.map((c) => c.high));
  const span = Math.max(1, maxP - minP);

  ctx.fillStyle = "#0b1220";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const step = w / candles.length;
  candles.forEach((c, i) => {
    const x = pad + i * step + step * 0.5;
    const yH = pad + ((maxP - c.high) / span) * h;
    const yL = pad + ((maxP - c.low) / span) * h;
    const yO = pad + ((maxP - c.open) / span) * h;
    const yC = pad + ((maxP - c.close) / span) * h;
    const up = c.close >= c.open;
    ctx.strokeStyle = up ? "#10b981" : "#f43f5e";
    ctx.fillStyle = up ? "#10b981" : "#f43f5e";
    ctx.beginPath();
    ctx.moveTo(x, yH);
    ctx.lineTo(x, yL);
    ctx.stroke();
    const bw = Math.max(2, step * 0.6);
    ctx.fillRect(x - bw / 2, Math.min(yO, yC), bw, Math.max(1.5, Math.abs(yC - yO)));
  });
}

// --- Custom Technical Screener ala TradingView ---
const BUILTIN_PRESETS = {
  all: [],
  radar_2y: [
    { type: "price_vs_ma", ma_type: "SMA", period: 50, op: "above" },
    { type: "price_vs_ma", ma_type: "EMA", period: 20, op: "above" },
    { type: "macd", fast: 12, slow: 26, signal: 9, op: "bullish" },
    { type: "rvol", period: 20, op: "above", value: 1.5 },
  ],
  ema10_sma30: [
    { type: "ma_cross", ma1_type: "EMA", period1: 10, op: "above", ma2_type: "SMA", period2: 30 },
  ],
  uptrend_100: [
    { type: "price_vs_ma", ma_type: "SMA", period: 100, op: "above" },
    { type: "price_vs_ma", ma_type: "EMA", period: 20, op: "above" },
  ],
  stoch_5_3: [
    { type: "stochastic", k_period: 5, d_period: 3, op: "below", value: 25, value2: 80 },
  ],
  rsi_sup: [
    { type: "rsi", period: 14, op: "below", value: 35, value2: 70 },
    { type: "near_sr", level: "support", max_pct: 3.5 },
  ],
  breakout: [
    { type: "price_vs_ma", ma_type: "EMA", period: 20, op: "above" },
    { type: "macd", fast: 12, slow: 26, signal: 9, op: "bullish" },
    { type: "rvol", period: 20, op: "above", value: 1.5 },
  ],
};

function defaultRuleForType(type) {
  switch (type) {
    case "price_vs_ma":
      return { type: "price_vs_ma", ma_type: "EMA", period: 20, op: "above" };
    case "ma_cross":
      return { type: "ma_cross", ma1_type: "EMA", period1: 10, op: "above", ma2_type: "SMA", period2: 30 };
    case "stochastic":
      return { type: "stochastic", k_period: 14, d_period: 3, op: "below", value: 20, value2: 80 };
    case "rsi":
      return { type: "rsi", period: 14, op: "below", value: 35, value2: 70 };
    case "macd":
      return { type: "macd", fast: 12, slow: 26, signal: 9, op: "bullish" };
    case "bollinger":
      return { type: "bollinger", period: 20, std: 2, op: "below_lower" };
    case "rvol":
      return { type: "rvol", period: 20, op: "above", value: 1.5 };
    case "change_pct":
      return { type: "change_pct", op: "above", value: 1.0, value2: 5.0 };
    case "near_sr":
      return { type: "near_sr", level: "support", max_pct: 3.5 };
    default:
      return { type: "price_vs_ma", ma_type: "EMA", period: 20, op: "above" };
  }
}

function renderRuleParamsHTML(rule) {
  if (rule.type === "price_vs_ma") {
    return `
      <span class="rule-label">Harga</span>
      <select data-field="op">
        <option value="above" ${rule.op === "above" ? "selected" : ""}>Di atas (&gt;)</option>
        <option value="below" ${rule.op === "below" ? "selected" : ""}>Di bawah (&lt;)</option>
        <option value="cross_up" ${rule.op === "cross_up" ? "selected" : ""}>Crosses Up</option>
        <option value="cross_down" ${rule.op === "cross_down" ? "selected" : ""}>Crosses Down</option>
      </select>
      <select data-field="ma_type">
        <option value="EMA" ${rule.ma_type === "EMA" ? "selected" : ""}>EMA</option>
        <option value="SMA" ${rule.ma_type === "SMA" ? "selected" : ""}>SMA</option>
      </select>
      <span class="rule-label">Periode</span>
      <input type="number" data-field="period" value="${rule.period ?? 20}" min="2" max="250" />
    `;
  }
  if (rule.type === "ma_cross") {
    return `
      <select data-field="ma1_type">
        <option value="EMA" ${rule.ma1_type === "EMA" ? "selected" : ""}>EMA</option>
        <option value="SMA" ${rule.ma1_type === "SMA" ? "selected" : ""}>SMA</option>
      </select>
      <input type="number" data-field="period1" value="${rule.period1 ?? 10}" min="2" max="250" title="Periode MA 1" />
      <select data-field="op">
        <option value="above" ${rule.op === "above" ? "selected" : ""}>Di atas (&gt;)</option>
        <option value="below" ${rule.op === "below" ? "selected" : ""}>Di bawah (&lt;)</option>
        <option value="cross_up" ${rule.op === "cross_up" ? "selected" : ""}>Crosses Up</option>
        <option value="cross_down" ${rule.op === "cross_down" ? "selected" : ""}>Crosses Down</option>
      </select>
      <select data-field="ma2_type">
        <option value="SMA" ${rule.ma2_type === "SMA" ? "selected" : ""}>SMA</option>
        <option value="EMA" ${rule.ma2_type === "EMA" ? "selected" : ""}>EMA</option>
      </select>
      <input type="number" data-field="period2" value="${rule.period2 ?? 30}" min="2" max="250" title="Periode MA 2" />
    `;
  }
  if (rule.type === "stochastic") {
    const showVal = ["below", "above", "between"].includes(rule.op);
    const showVal2 = rule.op === "between";
    return `
      <span class="rule-label">%K</span>
      <input type="number" data-field="k_period" value="${rule.k_period ?? 14}" min="2" max="100" />
      <span class="rule-label">%D</span>
      <input type="number" data-field="d_period" value="${rule.d_period ?? 3}" min="1" max="50" />
      <select data-field="op">
        <option value="below" ${rule.op === "below" ? "selected" : ""}>%K Di bawah (&lt;)</option>
        <option value="above" ${rule.op === "above" ? "selected" : ""}>%K Di atas (&gt;)</option>
        <option value="between" ${rule.op === "between" ? "selected" : ""}>%K Antara</option>
        <option value="cross_up" ${rule.op === "cross_up" ? "selected" : ""}>%K Crosses Up %D</option>
        <option value="cross_down" ${rule.op === "cross_down" ? "selected" : ""}>%K Crosses Down %D</option>
      </select>
      ${showVal ? `<input type="number" data-field="value" value="${rule.value ?? 20}" min="0" max="100" />` : ""}
      ${showVal2 ? `<span class="rule-label">s/d</span><input type="number" data-field="value2" value="${rule.value2 ?? 80}" min="0" max="100" />` : ""}
    `;
  }
  if (rule.type === "rsi") {
    const showVal2 = rule.op === "between";
    return `
      <span class="rule-label">Periode</span>
      <input type="number" data-field="period" value="${rule.period ?? 14}" min="2" max="100" />
      <select data-field="op">
        <option value="below" ${rule.op === "below" ? "selected" : ""}>Di bawah (&lt;)</option>
        <option value="above" ${rule.op === "above" ? "selected" : ""}>Di atas (&gt;)</option>
        <option value="between" ${rule.op === "between" ? "selected" : ""}>Antara</option>
      </select>
      <input type="number" data-field="value" value="${rule.value ?? 35}" min="0" max="100" />
      ${showVal2 ? `<span class="rule-label">s/d</span><input type="number" data-field="value2" value="${rule.value2 ?? 70}" min="0" max="100" />` : ""}
    `;
  }
  if (rule.type === "macd") {
    return `
      <span class="rule-label">Fast/Slow/Sig</span>
      <input type="number" data-field="fast" value="${rule.fast ?? 12}" min="2" max="100" />
      <input type="number" data-field="slow" value="${rule.slow ?? 26}" min="3" max="200" />
      <input type="number" data-field="signal" value="${rule.signal ?? 9}" min="2" max="100" />
      <select data-field="op">
        <option value="bullish" ${rule.op === "bullish" ? "selected" : ""}>MACD &gt; Signal (Bullish)</option>
        <option value="bearish" ${rule.op === "bearish" ? "selected" : ""}>MACD &lt; Signal (Bearish)</option>
        <option value="cross_up" ${rule.op === "cross_up" ? "selected" : ""}>Bullish Crossover</option>
        <option value="cross_down" ${rule.op === "cross_down" ? "selected" : ""}>Bearish Crossover</option>
        <option value="above_zero" ${rule.op === "above_zero" ? "selected" : ""}>MACD &gt; 0</option>
      </select>
    `;
  }
  if (rule.type === "bollinger") {
    return `
      <span class="rule-label">Periode</span>
      <input type="number" data-field="period" value="${rule.period ?? 20}" min="5" max="100" />
      <span class="rule-label">Std</span>
      <input type="number" data-field="std" value="${rule.std ?? 2}" step="0.5" min="0.5" max="4" />
      <select data-field="op">
        <option value="below_lower" ${rule.op === "below_lower" ? "selected" : ""}>Dekat/Di bawah Lower Band</option>
        <option value="above_upper" ${rule.op === "above_upper" ? "selected" : ""}>Dekat/Di atas Upper Band</option>
        <option value="above_mid" ${rule.op === "above_mid" ? "selected" : ""}>Di atas Middle Band</option>
        <option value="below_mid" ${rule.op === "below_mid" ? "selected" : ""}>Di bawah Middle Band</option>
      </select>
    `;
  }
  if (rule.type === "rvol") {
    return `
      <span class="rule-label">Rata-rata</span>
      <input type="number" data-field="period" value="${rule.period ?? 20}" min="2" max="100" />
      <select data-field="op">
        <option value="above" ${rule.op === "above" ? "selected" : ""}>Minimal (&ge;)</option>
        <option value="below" ${rule.op === "below" ? "selected" : ""}>Maksimal (&le;)</option>
      </select>
      <input type="number" data-field="value" value="${rule.value ?? 1.5}" step="0.1" min="0" max="50" />
      <span class="rule-label">x</span>
    `;
  }
  if (rule.type === "change_pct") {
    const showVal2 = rule.op === "between";
    return `
      <select data-field="op">
        <option value="above" ${rule.op === "above" ? "selected" : ""}>Naik Minimal (&ge;)</option>
        <option value="below" ${rule.op === "below" ? "selected" : ""}>Turun / Maks (&le;)</option>
        <option value="between" ${rule.op === "between" ? "selected" : ""}>Antara</option>
      </select>
      <input type="number" data-field="value" value="${rule.value ?? 1}" step="0.5" />
      ${showVal2 ? `<span class="rule-label">s/d</span><input type="number" data-field="value2" value="${rule.value2 ?? 5}" step="0.5" />` : ""}
      <span class="rule-label">%</span>
    `;
  }
  if (rule.type === "near_sr") {
    return `
      <select data-field="level">
        <option value="support" ${rule.level === "support" ? "selected" : ""}>Dekat Support (S1)</option>
        <option value="resistance" ${rule.level === "resistance" ? "selected" : ""}>Dekat Resistance (R1)</option>
      </select>
      <span class="rule-label">Jarak &le;</span>
      <input type="number" data-field="max_pct" value="${rule.max_pct ?? 3.5}" step="0.5" min="0.5" max="20" />
      <span class="rule-label">%</span>
    `;
  }
  return "";
}

function renderFilterBuilder() {
  const listEl = document.getElementById("filter-builder-list");
  document.getElementById("active-filter-count").textContent = `${state.customRules.length} filter aktif`;

  if (!state.customRules.length) {
    listEl.innerHTML = `<div class="builder-empty">Belum ada filter custom. Klik <strong>+ Tambah Filter Teknikal</strong> atau pilih preset di atas untuk menyaring saham.</div>`;
    return;
  }

  listEl.innerHTML = state.customRules
    .map(
      (rule, idx) => `
      <div class="rule-row" data-idx="${idx}">
        <select class="rule-type-select" data-idx="${idx}">
          <option value="price_vs_ma" ${rule.type === "price_vs_ma" ? "selected" : ""}>Harga vs MA (SMA/EMA)</option>
          <option value="ma_cross" ${rule.type === "ma_cross" ? "selected" : ""}>MA Cross (MA1 vs MA2)</option>
          <option value="stochastic" ${rule.type === "stochastic" ? "selected" : ""}>Stochastic (K, D)</option>
          <option value="rsi" ${rule.type === "rsi" ? "selected" : ""}>RSI (Custom)</option>
          <option value="macd" ${rule.type === "macd" ? "selected" : ""}>MACD (Custom)</option>
          <option value="bollinger" ${rule.type === "bollinger" ? "selected" : ""}>Bollinger Bands</option>
          <option value="rvol" ${rule.type === "rvol" ? "selected" : ""}>Volume (RVOL)</option>
          <option value="change_pct" ${rule.type === "change_pct" ? "selected" : ""}>Perubahan Harian (%)</option>
          <option value="near_sr" ${rule.type === "near_sr" ? "selected" : ""}>Jarak Support / Resist</option>
        </select>
        <div class="rule-params">${renderRuleParamsHTML(rule)}</div>
        <button class="btn-remove-rule" data-idx="${idx}" title="Hapus filter">✕</button>
      </div>`
    )
    .join("");

  listEl.querySelectorAll(".rule-type-select").forEach((sel) => {
    sel.addEventListener("change", () => {
      const idx = Number(sel.dataset.idx);
      state.customRules[idx] = defaultRuleForType(sel.value);
      document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
      renderFilterBuilder();
    });
  });

  listEl.querySelectorAll(".rule-row").forEach((row) => {
    const idx = Number(row.dataset.idx);
    row.querySelectorAll("[data-field]").forEach((inp) => {
      inp.addEventListener("change", () => {
        const field = inp.dataset.field;
        const val = inp.type === "number" ? Number(inp.value) : inp.value;
        state.customRules[idx][field] = val;
        document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
        if (field === "op") {
          renderFilterBuilder();
        }
      });
    });
  });

  listEl.querySelectorAll(".btn-remove-rule").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      state.customRules.splice(idx, 1);
      document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
      renderFilterBuilder();
      loadScreener();
    });
  });
}

// --- Saved Custom Presets (localStorage) ---
function loadSavedPresets() {
  try {
    return JSON.parse(localStorage.getItem("idx_pulse_presets") || "[]");
  } catch {
    return [];
  }
}

function renderSavedPresets() {
  const wrap = document.getElementById("custom-presets-wrap");
  const saved = loadSavedPresets();
  wrap.innerHTML = saved
    .map(
      (p, i) => `
      <button class="preset-btn saved-preset-btn" data-sidx="${i}">
        ★ ${p.name}<span class="preset-del" data-del="${i}" title="Hapus preset">×</span>
      </button>`
    )
    .join("");

  wrap.querySelectorAll(".saved-preset-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      if (e.target.dataset.del !== undefined) {
        const delIdx = Number(e.target.dataset.del);
        const list = loadSavedPresets();
        list.splice(delIdx, 1);
        localStorage.setItem("idx_pulse_presets", JSON.stringify(list));
        renderSavedPresets();
        return;
      }
      const sIdx = Number(btn.dataset.sidx);
      const item = loadSavedPresets()[sIdx];
      if (item) {
        state.customRules = JSON.parse(JSON.stringify(item.rules));
        document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        renderFilterBuilder();
        loadScreener();
      }
    });
  });
}

async function ensureStocksLoaded() {
  if (state.allStocksLoaded) return;
  try {
    const res = await fetch("/api/stocks");
    const json = await res.json();
    state.allStocksLoaded = true;

    const total = json.total || (json.stocks || []).length;
    const univAll = document.querySelector('#screener-universe option[value="all"]');
    if (univAll && total) univAll.textContent = `Semua Saham BEI (${total})`;
    const heading = document.getElementById("screener-heading");
    if (heading && total) heading.textContent = `Custom Technical Screener BEI (${total} Saham Indonesia)`;

    // Populate top search autocomplete datalist
    const dl = document.getElementById("idx-all-datalist");
    if (dl && !dl.children.length) {
      dl.innerHTML = (json.stocks || [])
        .map((s) => `<option value="${s.ticker}">${s.name} (${s.sector})</option>`)
        .join("");
    }

    // Populate sectors
    const sectorSel = document.getElementById("screener-sector");
    if (sectorSel.options.length <= 1) {
      (json.sectors || []).forEach((sec) => {
        const opt = document.createElement("option");
        opt.value = sec;
        opt.textContent = sec;
        sectorSel.appendChild(opt);
      });
    }
  } catch {}
}

async function loadScreener() {
  await ensureStocksLoaded();
  const myToken = ++state.scanToken;
  const tbody = document.getElementById("screener-tbody");
  const progWrap = document.getElementById("scan-progress-wrap");
  const progText = document.getElementById("scan-progress-text");
  const progFill = document.getElementById("scan-bar-fill");

  const universe = document.getElementById("screener-universe").value;
  const tf = document.getElementById("screener-tf").value;
  const sector = document.getElementById("screener-sector").value;
  const signal = document.getElementById("screener-signal").value;

  state.screenerItems = [];
  state.screenerLoaded = true;
  tbody.innerHTML = `<tr><td colspan="11" class="loading-cell">Memulai pemindaian saham BEI...</td></tr>`;
  progWrap.classList.remove("hidden");
  progFill.style.width = "4%";
  progText.textContent = `Menyiapkan scan (${universe.toUpperCase()})...`;

  let offset = 0;
  let scannedTotal = 0;
  let totalUniverse = 0;
  const batchLimit = 15; // Batch kecil & cepat (~1-2 detik/request, anti-timeout di Render)

  const fetchBatchSafe = async (curOffset) => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const res = await fetch("/api/screener/custom", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          range: tf,
          universe,
          sector,
          signal,
          offset: curOffset,
          limit: batchLimit,
          rules: state.customRules,
        }),
      });
      const rawText = await res.text();
      let parsed = null;
      try {
        parsed = JSON.parse(rawText);
      } catch {
        parsed = null;
      }
      if (res.ok && parsed && !parsed.error) {
        return parsed;
      }
      if (attempt === 0) {
        await new Promise((r) => setTimeout(r, 700));
      } else {
        throw new Error(parsed?.error || `Server sibuk (HTTP ${res.status}), coba ulangi scan.`);
      }
    }
  };

  try {
    while (myToken === state.scanToken) {
      const json = await fetchBatchSafe(offset);
      if (myToken !== state.scanToken) return;

      totalUniverse = json.total_universe || 0;
      scannedTotal += json.batch_scanned || 0;
      if (json.items && json.items.length) {
        state.screenerItems.push(...json.items);
      }
      updateSourceBadge(json.source_summary);

      const pct = totalUniverse > 0 ? Math.min(100, Math.round((scannedTotal / totalUniverse) * 100)) : 100;
      progFill.style.width = `${pct}%`;
      progText.textContent = `Memindai ${scannedTotal} / ${totalUniverse} saham BEI (${pct}%) • ${state.screenerItems.length} lolos filter`;

      renderScreenerTable();

      if (!json.has_more || json.next_offset === null) {
        break;
      }
      offset = json.next_offset;
    }

    if (myToken === state.scanToken) {
      progText.textContent = `Selesai memindai ${scannedTotal} saham BEI • ${state.screenerItems.length} emiten lolos filter.`;
      setTimeout(() => {
        if (myToken === state.scanToken) progWrap.classList.add("hidden");
      }, 1800);
    }
  } catch (err) {
    if (myToken === state.scanToken) {
      progWrap.classList.add("hidden");
      tbody.innerHTML = `<tr><td colspan="11" class="loading-cell text-rose">Gagal memuat screener: ${err.message}</td></tr>`;
    }
  }
}

function buildFactorTags(item) {
  if (item.rule_results && item.rule_results.length) {
    return `<div class="factor-tags">${item.rule_results
      .map((rr) => `<span class="ftag bull">${rr.label}: ${rr.value}</span>`)
      .join("")}</div>`;
  }
  const f = item.factors || {};
  const tags = [];
  if (f.above_ema20) tags.push(`<span class="ftag bull">&gt;EMA20</span>`);
  if (f.golden_cross_20_50) tags.push(`<span class="ftag bull">20&gt;50</span>`);
  if (f.above_sma200) tags.push(`<span class="ftag">&gt;SMA200</span>`);
  if (f.macd_bullish) tags.push(`<span class="ftag bull">MACD+</span>`);
  if (item.rsi !== null && item.rsi < 35) tags.push(`<span class="ftag warn">RSI OS</span>`);
  if ((item.rvol || 0) >= 1.5) tags.push(`<span class="ftag bull">VOL ${fmtNum(item.rvol, 1)}x</span>`);
  if (f.near_support) tags.push(`<span class="ftag bull">Near S1</span>`);
  if (!tags.length) tags.push(`<span class="small-muted">-</span>`);
  return `<div class="factor-tags">${tags.slice(0, 5).join("")}</div>`;
}

function renderScreenerTable() {
  const filtered = [...state.screenerItems];
  const dir = state.sortDir === "asc" ? 1 : -1;
  filtered.sort((a, b) => {
    const va = a[state.sortKey];
    const vb = b[state.sortKey];
    if (typeof va === "string") return va.localeCompare(vb) * dir;
    return ((va ?? -999999) - (vb ?? -999999)) * dir;
  });

  document.getElementById("kpi-total").textContent = filtered.length;
  document.getElementById("kpi-bullish").textContent = filtered.filter((i) => ["BUY", "STRONG BUY"].includes(i.signal)).length;
  document.getElementById("kpi-neutral").textContent = filtered.filter((i) => i.signal === "NEUTRAL").length;
  document.getElementById("kpi-bearish").textContent = filtered.filter((i) => ["SELL", "STRONG SELL"].includes(i.signal)).length;

  const tbody = document.getElementById("screener-tbody");
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="11" class="loading-cell">Tidak ada saham IDX yang cocok dengan semua aturan filter Anda. Coba longgarkan angka/periode filter atau klik <strong>Reset</strong>.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((item) => {
      const chgCls = item.change_pct >= 0 ? "text-emerald" : "text-rose";
      const sign = item.change_pct >= 0 ? "+" : "";
      const sCls = signalClass(item.signal);
      return `
        <tr data-ticker="${item.ticker}">
          <td class="mono"><strong>${item.ticker}</strong></td>
          <td>${item.name}</td>
          <td><span class="pill-muted">${item.sector}</span></td>
          <td class="num mono">${fmtIDR(item.close)}</td>
          <td class="num mono ${chgCls}">${sign}${fmtNum(item.change_pct, 2)}%</td>
          <td class="num mono">${item.rsi !== null ? fmtNum(item.rsi, 1) : "-"}</td>
          <td class="num mono">${fmtNum(item.rvol, 2)}x</td>
          <td>${buildFactorTags(item)}</td>
          <td class="num mono">${fmtIDR(item.nearest_support)} / ${fmtIDR(item.nearest_resistance)}</td>
          <td class="num mono"><strong>${item.score > 0 ? "+" : ""}${item.score}</strong></td>
          <td><span class="signal-badge ${sCls}" style="padding:3px 9px;font-size:11px;">${item.signal}</span></td>
        </tr>`;
    })
    .join("");

  tbody.querySelectorAll("tr[data-ticker]").forEach((tr) => {
    tr.addEventListener("click", () => {
      switchTab("analyzer");
      loadAnalysis(tr.dataset.ticker, state.range);
    });
  });
}

function applyPreset(presetName) {
  state.customRules = JSON.parse(JSON.stringify(BUILTIN_PRESETS[presetName] || []));
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.preset === presetName));
  renderFilterBuilder();
  loadScreener();
}

function switchTab(tabName) {
  document.querySelectorAll(".nav-tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });
  if (tabName === "screener" && !state.screenerLoaded) {
    loadScreener();
  }
  if (tabName === "analyzer" && state.data) {
    setTimeout(() => renderCharts(state.data), 60);
  }
}

// --- Event Listeners ---
document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const val = document.getElementById("ticker-input").value.trim();
  if (val) {
    switchTab("analyzer");
    loadAnalysis(val, state.range);
  }
});

// --- Customizable Pinned Watchlist Bar (localStorage) ---
function loadPinnedTickers() {
  try {
    const saved = JSON.parse(localStorage.getItem("idx_pulse_pins") || "null");
    if (Array.isArray(saved) && saved.length > 0) return saved;
  } catch {}
  return [...DEFAULT_PINS];
}

function savePinnedTickers() {
  try {
    localStorage.setItem("idx_pulse_pins", JSON.stringify(state.pinnedTickers));
  } catch {}
}

function renderPinnedChips() {
  const wrap = document.getElementById("quick-chips");
  if (!wrap) return;
  wrap.innerHTML = state.pinnedTickers
    .map((tk) => {
      const active = tk === state.ticker ? " active" : "";
      const del = state.editingPins ? `<span class="chip-del" data-del="${tk}" title="Hapus dari pin">×</span>` : "";
      return `<button class="chip${active}" data-ticker="${tk}">${tk}${del}</button>`;
    })
    .join("");

  wrap.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", (e) => {
      if (e.target.dataset.del) {
        const delTk = e.target.dataset.del;
        state.pinnedTickers = state.pinnedTickers.filter((t) => t !== delTk);
        if (!state.pinnedTickers.length) state.pinnedTickers = ["IHSG"];
        savePinnedTickers();
        renderPinnedChips();
        return;
      }
      switchTab("analyzer");
      loadAnalysis(chip.dataset.ticker, state.range);
    });
  });

  const pinCurBtn = document.getElementById("btn-pin-current");
  if (pinCurBtn) {
    const isPinned = state.pinnedTickers.includes(state.ticker);
    pinCurBtn.textContent = isPinned ? "★ Ter-pin" : `+ Pin ${state.ticker}`;
    pinCurBtn.classList.toggle("active", isPinned);
  }
}

document.getElementById("btn-pin-current")?.addEventListener("click", () => {
  const tk = state.ticker;
  if (!tk) return;
  if (state.pinnedTickers.includes(tk)) {
    if (state.pinnedTickers.length > 1) {
      state.pinnedTickers = state.pinnedTickers.filter((t) => t !== tk);
    }
  } else {
    state.pinnedTickers.push(tk);
  }
  savePinnedTickers();
  renderPinnedChips();
});

document.getElementById("btn-edit-pins")?.addEventListener("click", () => {
  state.editingPins = !state.editingPins;
  document.getElementById("btn-edit-pins").classList.toggle("active", state.editingPins);
  document.getElementById("btn-edit-pins").textContent = state.editingPins ? "✓ Selesai" : "✎ Atur";
  document.getElementById("pin-add-form")?.classList.toggle("hidden", !state.editingPins);
  renderPinnedChips();
});

document.getElementById("pin-add-form")?.addEventListener("submit", (e) => {
  e.preventDefault();
  const inp = document.getElementById("pin-add-input");
  const raw = (inp.value || "").trim().toUpperCase().replace(/\.JK$/i, "");
  const tk = raw === "^JKSE" || raw === "JKSE" ? "IHSG" : raw;
  if (tk && !state.pinnedTickers.includes(tk)) {
    state.pinnedTickers.push(tk);
    savePinnedTickers();
    renderPinnedChips();
  }
  inp.value = "";
});

document.getElementById("btn-reset-pins")?.addEventListener("click", () => {
  state.pinnedTickers = [...DEFAULT_PINS];
  savePinnedTickers();
  renderPinnedChips();
});

document.querySelectorAll(".range-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.range = btn.dataset.range;
    loadAnalysis(state.ticker, state.range);
    if (state.screenerLoaded) loadScreener();
  });
});

document.querySelectorAll(".nav-tab").forEach((tab) => {
  tab.addEventListener("click", () => switchTab(tab.dataset.tab));
});

document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => setChartMode(btn.dataset.mode));
});

[
  "toggle-supertrend", "toggle-st-cloud", "toggle-vwap", "toggle-ichi", "toggle-ema9",
  "toggle-ema20", "toggle-sma50", "toggle-sma200", "toggle-cma", "toggle-bb", "toggle-sr",
].forEach((id) => {
  const el = document.getElementById(id);
  if (el) el.addEventListener("change", () => { if (state.data) renderCharts(state.data); });
});

document.getElementById("btn-apply-chart-params")?.addEventListener("click", () => {
  const cmaChk = document.getElementById("toggle-cma");
  if (cmaChk) cmaChk.checked = true;
  loadAnalysis(state.ticker, state.range);
});

document.getElementById("calc-capital").addEventListener("input", recalcLot);
document.getElementById("calc-risk-pct").addEventListener("input", recalcLot);
document.getElementById("screener-universe").addEventListener("change", loadScreener);
document.getElementById("screener-tf").addEventListener("change", loadScreener);
document.getElementById("screener-sector").addEventListener("change", loadScreener);
document.getElementById("screener-signal").addEventListener("change", loadScreener);
document.getElementById("btn-refresh-screener").addEventListener("click", loadScreener);
document.getElementById("btn-stop-scan").addEventListener("click", () => {
  state.scanToken += 1;
  document.getElementById("scan-progress-text").textContent = `Scan dihentikan • Menampilkan ${state.screenerItems.length} saham yang sudah ditemukan.`;
});

document.getElementById("btn-reset-filters").addEventListener("click", () => {
  document.getElementById("screener-sector").value = "ALL";
  document.getElementById("screener-signal").value = "ALL";
  applyPreset("all");
});

document.getElementById("btn-add-rule").addEventListener("click", () => {
  state.customRules.push(defaultRuleForType("price_vs_ma"));
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
  renderFilterBuilder();
});

document.getElementById("btn-save-preset").addEventListener("click", () => {
  if (!state.customRules.length) {
    alert("Tambahkan minimal 1 filter teknikal terlebih dahulu sebelum menyimpan preset.");
    return;
  }
  const name = prompt("Nama preset strategi Anda (mis. Swing EMA10/30):");
  if (!name || !name.trim()) return;
  const list = loadSavedPresets();
  list.push({ name: name.trim().slice(0, 24), rules: JSON.parse(JSON.stringify(state.customRules)) });
  localStorage.setItem("idx_pulse_presets", JSON.stringify(list));
  renderSavedPresets();
});

document.querySelectorAll(".preset-btn").forEach((btn) => {
  btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
});

renderFilterBuilder();
renderSavedPresets();

document.querySelectorAll(".screener-table th.sortable").forEach((th) => {
  th.addEventListener("click", () => {
    const key = th.dataset.sort;
    if (state.sortKey === key) {
      state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
    } else {
      state.sortKey = key;
      state.sortDir = "desc";
    }
    renderScreenerTable();
  });
});

window.addEventListener("resize", () => {
  if (state.data && document.getElementById("tab-analyzer").classList.contains("active")) {
    renderCharts(state.data);
  }
});

// --- Auto-Refresh Timer (30 detik) ---
function startAutoRefreshLoop() {
  if (state.timerId) clearInterval(state.timerId);
  const btn = document.getElementById("btn-autorefresh");
  state.timerId = setInterval(() => {
    if (!state.autoRefresh) return;
    state.countdown -= 1;
    if (state.countdown <= 0) {
      state.countdown = 30;
      if (document.getElementById("tab-analyzer").classList.contains("active")) {
        loadAnalysis(state.ticker, state.range, true);
      }
    }
    btn.textContent = `Auto ${state.countdown}d: ON`;
  }, 1000);
}

document.getElementById("btn-autorefresh").addEventListener("click", () => {
  state.autoRefresh = !state.autoRefresh;
  const btn = document.getElementById("btn-autorefresh");
  btn.classList.toggle("active", state.autoRefresh);
  if (state.autoRefresh) {
    state.countdown = 30;
    btn.textContent = `Auto 30d: ON`;
  } else {
    btn.textContent = `Auto: OFF`;
  }
});

// --- Dark / Light Theme Switcher ---
function applyTheme(theme, rerender = true) {
  state.theme = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", state.theme);
  try {
    localStorage.setItem("idx_pulse_theme", state.theme);
  } catch {}
  const btn = document.getElementById("btn-theme");
  if (btn) {
    btn.textContent = state.theme === "light" ? "☾ Dark" : "☀ Light";
  }
  if (rerender && state.data) {
    if (state.chartMode === "tv") {
      renderTradingViewWidget(state.data.meta?.tv_symbol || `IDX:${state.ticker}`);
    } else {
      renderCharts(state.data);
    }
  }
}

document.getElementById("btn-theme")?.addEventListener("click", () => {
  applyTheme(state.theme === "dark" ? "light" : "dark", true);
});

// --- Floating AI Stock Analyst Chat ---
const chatState = {
  history: [],
  busy: false,
};

function formatChatMarkdown(raw) {
  const esc = String(raw || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  return esc
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/_(.+?)_/g, "<em>$1</em>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>");
}

function appendChatBubble(role, text, isTyping = false) {
  const box = document.getElementById("chat-messages");
  const div = document.createElement("div");
  div.className = `chat-msg ${role}${isTyping ? " typing" : ""}`;
  div.innerHTML = isTyping ? text : formatChatMarkdown(text);
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
  return div;
}

async function sendChatMessage(text) {
  const clean = (text || "").trim();
  if (!clean || chatState.busy) return;

  chatState.busy = true;
  const input = document.getElementById("chat-input");
  const sendBtn = document.getElementById("chat-send");
  input.value = "";
  sendBtn.disabled = true;

  appendChatBubble("user", clean);
  const typingEl = appendChatBubble("bot", "Sedang menganalisis data pasar live...", true);

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: clean,
        ticker: state.ticker,
        range: state.range,
        history: chatState.history.slice(-6),
      }),
    });
    const json = await res.json();
    typingEl.remove();
    if (!res.ok || json.error) {
      throw new Error(json.error || "Gagal memproses pesan.");
    }
    const reply = json.reply || "Maaf, saya belum bisa memproses pertanyaan tersebut.";
    appendChatBubble("bot", reply);

    const sub = document.getElementById("chat-mode-sub");
    if (sub) {
      sub.textContent = json.mode === "gemini" ? "Powered by Gemini AI • Data Live" : "Analis Teknikal Live BEI";
    }

    chatState.history.push({ role: "user", text: clean });
    chatState.history.push({ role: "model", text: reply });
  } catch (err) {
    typingEl.remove();
    appendChatBubble("bot", `Maaf, terjadi gangguan: ${err.message}`);
  } finally {
    chatState.busy = false;
    sendBtn.disabled = false;
    input.focus();
  }
}

document.getElementById("chat-fab")?.addEventListener("click", () => {
  const drawer = document.getElementById("chat-drawer");
  drawer.classList.toggle("hidden");
  if (!drawer.classList.contains("hidden")) {
    document.getElementById("chat-input")?.focus();
  }
});

document.getElementById("chat-close")?.addEventListener("click", () => {
  document.getElementById("chat-drawer")?.classList.add("hidden");
});

document.getElementById("chat-clear")?.addEventListener("click", () => {
  chatState.history = [];
  const box = document.getElementById("chat-messages");
  box.innerHTML = `<div class="chat-msg bot">Chat dibersihkan. Tanyakan analisis saham Indonesia apa saja!</div>`;
});

document.getElementById("chat-form")?.addEventListener("submit", (e) => {
  e.preventDefault();
  sendChatMessage(document.getElementById("chat-input")?.value || "");
});

document.querySelectorAll(".chat-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const q = chip.dataset.q;
    if (q) sendChatMessage(q);
  });
});

// Init
state.pinnedTickers = loadPinnedTickers();
renderPinnedChips();
applyTheme((() => { try { return localStorage.getItem("idx_pulse_theme") || "dark"; } catch { return "dark"; } })(), false);
ensureStocksLoaded();
loadAnalysis("IHSG", "1y");
startAutoRefreshLoop();
