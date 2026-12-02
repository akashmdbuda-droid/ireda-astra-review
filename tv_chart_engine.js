/**
 * Shared TradingView Lightweight Charts v5 Engine for India & US Demand & Supply Hubs.
 *
 * Features:
 * - True 60fps TradingView Canvas (no clunky bottom horizontal scrollbar!)
 * - Native Multi-Pane layout: Pane 0 (Price + EMAs + Anchored Demand/Supply Zones),
 *   Pane 1 (VSA Color-Coded Volume Histogram + 20-bar Volume MA dotted line)
 * - Native TradingView interactions: mouse-wheel / trackpad pinch zoom, drag-to-pan,
 *   drag Right Price Axis vertically to scale price, drag Bottom Time Axis horizontally,
 *   double-click axes to reset, PLUS 2-finger vertical pinch-to-zoom & Shift+Wheel vertical zoom
 * - Floating "Auto ↺" quick-reset button & fixed top OHLCV bar with RVOL + VSA tags
 */
(function (global) {
  "use strict";

  function fmtVol(v) {
    if (v === null || v === undefined || !Number.isFinite(Number(v)) || Number(v) < 0) return "—";
    const n = Number(v);
    if (n === 0) return "0";
    if (n >= 1e9) return (n / 1e9).toFixed(2) + "B";
    if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
    if (n >= 1e3) return (n / 1e3).toFixed(0) + "K";
    return String(Math.round(n));
  }

  function fmtPrice(v, ccy, locale) {
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
    return ccy + Number(v).toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function findLogicalIndexForDate(sortedDates, targetIso) {
    if (!sortedDates.length || !targetIso) return 0;
    if (targetIso <= sortedDates[0]) return 0;
    if (targetIso >= sortedDates[sortedDates.length - 1]) return sortedDates.length - 1;
    let lo = 0;
    let hi = sortedDates.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (sortedDates[mid] < targetIso) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  // Custom Canvas Primitive for Anchored Demand & Supply Rectangles + Origin Dots + Pill Labels
  class DemandSupplyZonesPrimitive {
    constructor(zones, sortedDates, theme, opts) {
      this._zones = zones || [];
      this._dates = sortedDates || [];
      this._theme = theme;
      this._opts = opts || {};
      this._chart = null;
      this._series = null;
      this._computed = [];
      this._bgView = {
        zOrder: () => "bottom",
        renderer: () => ({
          draw: (target) => this._drawBoxes(target),
        }),
      };
      this._fgView = {
        zOrder: () => "top",
        renderer: () => ({
          draw: (target) => this._drawLabels(target),
        }),
      };
    }

    attached({ chart, series }) {
      this._chart = chart;
      this._series = series;
      this.updateAllViews();
    }

    detached() {
      this._chart = null;
      this._series = null;
      this._computed = [];
    }

    updateAllViews() {
      if (!this._chart || !this._series) {
        this._computed = [];
        return;
      }
      const ts = this._chart.timeScale();
      const out = [];
      for (const z of this._zones) {
        const yHiVal = Math.max(z.proximal, z.distal);
        const yLoVal = Math.min(z.proximal, z.distal);
        const yTop = this._series.priceToCoordinate(yHiVal);
        const yBot = this._series.priceToCoordinate(yLoVal);
        if (yTop === null || yBot === null || !Number.isFinite(yTop) || !Number.isFinite(yBot)) continue;

        const baseIso = z.base_date || z.date;
        const idx = findLogicalIndexForDate(this._dates, baseIso);
        const rawX = ts.logicalToCoordinate(idx);
        const anchoredLeft = rawX === null || !Number.isFinite(rawX) || rawX < 0;
        const xStart = anchoredLeft ? 0 : rawX;
        out.push({
          z,
          yTop,
          yBot,
          xStart,
          anchoredInView: !anchoredLeft,
          yLoVal,
          yHiVal,
        });
      }
      this._computed = out;
    }

    paneViews() {
      return [this._bgView, this._fgView];
    }

    _zoneStyle(z) {
      const isDem = z.kind === "DEMAND";
      const isHi = !!(this._opts.highlightKey && z.pattern.includes(this._opts.highlightKey));
      let fill = isDem ? "rgba(56, 189, 248, 0.16)" : "rgba(244, 63, 94, 0.15)";
      let stroke = isDem ? "#38bdf8" : "#f43f5e";
      if (isDem && ["Y", "H", "Q"].includes(z.tf)) {
        fill = "rgba(148, 163, 184, 0.20)";
        stroke = this._theme.muted;
      } else if (isDem && (z.tf === "M" || z.single_opp)) {
        fill = "rgba(34, 197, 94, 0.18)";
        stroke = "#22c55e";
      }
      if (isHi) {
        fill = isDem ? "rgba(34, 197, 94, 0.28)" : "rgba(244, 63, 94, 0.26)";
        stroke = isDem ? "#22c55e" : "#f43f5e";
      }
      return { fill, stroke, isHi };
    }

    _drawBoxes(target) {
      if (!this._computed.length) return;
      target.useMediaCoordinateSpace((scope) => {
        const ctx = scope.context;
        const W = scope.mediaSize.width;
        const H = scope.mediaSize.height;
        ctx.save();
        for (const item of this._computed) {
          if (item.yBot < 0 || item.yTop > H) continue;
          const y1 = Math.max(0, Math.min(H, item.yTop));
          const y2 = Math.max(0, Math.min(H, item.yBot));
          const boxH = Math.max(3, y2 - y1);
          const x1 = Math.max(0, Math.min(W - 18, item.xStart));
          const boxW = Math.max(18, W - x1);
          const { fill, stroke, isHi } = this._zoneStyle(item.z);

          ctx.fillStyle = fill;
          ctx.fillRect(x1, y1, boxW, boxH);

          ctx.strokeStyle = stroke;
          ctx.lineWidth = isHi ? 1.8 : 1;
          ctx.setLineDash(isHi ? [] : [4, 3]);
          ctx.strokeRect(x1 + 0.5, y1 + 0.5, Math.max(1, boxW - 1), Math.max(1, boxH - 1));
          ctx.setLineDash([]);
        }
        ctx.restore();
      });
    }

    _drawLabels(target) {
      if (!this._computed.length) return;
      const showLabels = this._opts.showLabels !== false;
      const formatZoneLabel = this._opts.formatZoneLabel;
      const pillBg = this._theme.dark ? "rgba(11, 18, 32, 0.80)" : "rgba(255, 255, 255, 0.86)";

      target.useMediaCoordinateSpace((scope) => {
        const ctx = scope.context;
        const W = scope.mediaSize.width;
        const H = scope.mediaSize.height;
        const drawnY = [];

        ctx.save();
        ctx.font = '700 10px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
        ctx.textBaseline = "middle";

        for (const item of this._computed) {
          if (item.yBot < 0 || item.yTop > H) continue;
          const y1 = Math.max(0, Math.min(H, item.yTop));
          const y2 = Math.max(0, Math.min(H, item.yBot));
          const x1 = Math.max(0, Math.min(W - 18, item.xStart));
          const { stroke, isHi } = this._zoneStyle(item.z);

          // Origin base-candle dot
          if (item.anchoredInView && item.xStart >= 2 && item.xStart <= W - 2) {
            ctx.beginPath();
            ctx.arc(item.xStart, (y1 + y2) / 2, isHi ? 4.5 : 3.2, 0, Math.PI * 2);
            ctx.fillStyle = stroke;
            ctx.fill();
            ctx.lineWidth = 1.2;
            ctx.strokeStyle = this._theme.bg;
            ctx.stroke();
          }

          if (showLabels && typeof formatZoneLabel === "function") {
            const lblY = Math.max(11, Math.min(H - 11, y1 + 11));
            const collide = !isHi && drawnY.some((py) => Math.abs(py - lblY) < 17);
            if (!collide) {
              drawnY.push(lblY);
              const txt = formatZoneLabel(item.z, item.yLoVal, item.yHiVal);
              const tw = ctx.measureText(txt).width;
              const padX = 5;
              const pillW = tw + padX * 2;
              const pillH = 15;
              const lblX = Math.max(6, Math.min(x1 + 8, W - pillW - 6));

              ctx.fillStyle = pillBg;
              ctx.beginPath();
              if (ctx.roundRect) ctx.roundRect(lblX, lblY - pillH / 2, pillW, pillH, 3);
              else ctx.rect(lblX, lblY - pillH / 2, pillW, pillH);
              ctx.fill();

              ctx.fillStyle = stroke;
              ctx.fillText(txt, lblX + padX, lblY + 0.5);
            }
          }
        }
        ctx.restore();
      });
    }
  }

  function renderTradingViewChart(containerId, stock, tf, opts) {
    const o = opts || {};
    const container = document.getElementById(containerId);
    if (!container || !stock || typeof global.LightweightCharts === "undefined") return null;

    const rawBars = (stock.charts && stock.charts[tf]) || [];
    if (!rawBars.length) return null;

    const LWC = global.LightweightCharts;
    const ccy = o.currency || "₹";
    const locale = o.locale || (ccy === "$" ? "en-US" : "en-IN");
    const mode = o.mode || "beginner";
    const showTested = Boolean(o.showTested);
    const allTfs = Boolean(o.allTfs);
    const showLabels = o.showLabels !== false;
    const showVolume = o.showVolume !== false;
    const highlightKey = o.highlightKey || "";
    const theme = o.theme || { dark: true, bg: "#0b1220", plotBg: "#0f172a", grid: "#1e293b", border: "#334155", fg: "#f8fafc", muted: "#94a3b8", accent: "#38bdf8" };

    const ohlcBarEl = o.ohlcBarId ? document.getElementById(o.ohlcBarId) : null;
    const keyStripEl = o.keyStripId ? document.getElementById(o.keyStripId) : null;
    const volStoryEl = o.volStoryId ? document.getElementById(o.volStoryId) : null;

    // Deduplicate & ensure strictly ascending dates (required by Lightweight Charts)
    const dedupMap = new Map();
    for (const b of rawBars) {
      if (b && b[0] && b[1] != null && b[4] != null) dedupMap.set(String(b[0]), b);
    }
    const sortedBars = [...dedupMap.entries()].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0)).map((x) => x[1]);
    if (!sortedBars.length) return null;

    const rawVols = sortedBars.map((b) => Number(b[7] || 0));
    const barObjs = sortedBars.map((b, i) => {
      const prevClose = i > 0 ? sortedBars[i - 1][4] : b[1];
      const v = rawVols[i];
      const vWin = [];
      for (let j = Math.max(0, i - 20); j < i; j++) {
        if (rawVols[j] > 0) vWin.push(rawVols[j]);
      }
      const volMa = vWin.length >= 2 ? vWin.reduce((a, x) => a + x, 0) / vWin.length : null;
      const rvol = volMa && v > 0 ? v / volMa : null;
      const rng = Math.max(b[2] - b[3], 0.0001);
      const clv = Math.round(((b[4] - b[3]) / rng) * 100);
      const up = b[4] >= b[1];
      let vCol = up ? "rgba(34, 197, 94, 0.50)" : "rgba(239, 68, 68, 0.46)";
      let vsaTag = "";
      if (rvol !== null) {
        if (rvol >= 1.8 && clv <= 45 && up) { vCol = "#f59e0b"; vsaTag = "Wall/Stall"; }
        else if (rvol >= 1.8 && up) { vCol = "#22c55e"; vsaTag = "Surge"; }
        else if (rvol >= 1.8 && !up) { vCol = "#ef4444"; vsaTag = "Heavy Sell"; }
        else if (rvol <= 0.6 && v > 0) { vsaTag = "Dry-Up"; }
      }
      return {
        date: String(b[0]),
        o: Number(b[1]), h: Number(b[2]), l: Number(b[3]), c: Number(b[4]),
        e20: b[5] != null ? Number(b[5]) : null,
        e50: b[6] != null ? Number(b[6]) : null,
        v, volMa, rvol, clv, vCol, vsaTag, prevClose: Number(prevClose),
      };
    });

    const hasVol = showVolume && barObjs.some((b) => b.v > 0);
    const chartHeight = window.innerWidth <= 640 ? (hasVol ? 410 : 350) : (hasVol ? 520 : 450);

    // Clear container and create inner mount + TradingView floating Auto/Reset button
    container.innerHTML = "";
    container.style.position = "relative";
    container.style.height = chartHeight + "px";
    container.style.minHeight = chartHeight + "px";
    container.style.touchAction = "none";

    const mountEl = document.createElement("div");
    mountEl.style.width = "100%";
    mountEl.style.height = "100%";
    container.appendChild(mountEl);

    const resetBtn = document.createElement("button");
    resetBtn.type = "button";
    resetBtn.className = "tv-auto-btn";
    resetBtn.textContent = "Auto ↺";
    resetBtn.title = "Reset zoom & auto-scale (or double-click price/time axis)";
    resetBtn.setAttribute("aria-label", "Reset chart zoom and auto-scale");
    container.appendChild(resetBtn);

    if (typeof o.renderVolStory === "function") o.renderVolStory(volStoryEl, stock);

    const tfNames = { Y: "Yearly", H: "Half-Yearly", Q: "Quarterly", M: "Monthly", W: "Weekly", D: "Daily" };
    const barByDate = new Map(barObjs.map((b) => [b.date, b]));
    const latestBar = barObjs[barObjs.length - 1];
    const sortedDates = barObjs.map((b) => b.date);

    const fmtBarDate = (iso) => {
      const dt = new Date(iso + "T00:00:00Z");
      if (tf === "Y") return String(dt.getUTCFullYear());
      if (tf === "H") return dt.getUTCFullYear() + "-" + (dt.getUTCMonth() < 6 ? "H1" : "H2");
      if (tf === "Q") return dt.getUTCFullYear() + "-Q" + (Math.floor(dt.getUTCMonth() / 3) + 1);
      if (tf === "M") return dt.toLocaleDateString(locale === "en-US" ? "en-US" : "en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
      return dt.toLocaleDateString(locale === "en-US" ? "en-US" : "en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
    };

    const renderOhlcBar = (bar) => {
      if (!ohlcBarEl || !bar) return;
      const up = bar.c >= bar.o;
      const cCol = up ? "var(--green)" : "var(--red)";
      const baseRef = bar.prevClose || bar.o || 1;
      const chgPct = ((bar.c - baseRef) / baseRef) * 100;
      const bodyPct = Math.round((Math.abs(bar.c - bar.o) / Math.max(bar.h - bar.l, 0.0001)) * 100);
      const rvolStr = bar.rvol !== null ? ` (${bar.rvol.toFixed(1)}×)` : "";
      const rvolCol = bar.vsaTag === "Surge" ? "var(--green)" : bar.vsaTag === "Wall/Stall" ? "var(--amber)" : bar.vsaTag === "Heavy Sell" ? "var(--red)" : bar.vsaTag === "Dry-Up" ? "var(--accent)" : "var(--fg)";
      const volHtml = bar.v > 0
        ? `<span>Vol <strong style="color:${rvolCol};">${fmtVol(bar.v)}${rvolStr}</strong>${bar.vsaTag ? ` <strong style="color:${rvolCol};">[${bar.vsaTag}]</strong>` : ""}</span>`
        : "";
      const emaHtml =
        (bar.e20 !== null ? `<span>EMA20 <strong style="color:#38bdf8;">${fmtPrice(bar.e20, ccy, locale)}</strong></span>` : "") +
        (bar.e50 !== null ? `<span>EMA50 <strong style="color:#d946ef;">${fmtPrice(bar.e50, ccy, locale)}</strong></span>` : "");

      ohlcBarEl.innerHTML =
        `<div class="ohlc-items">` +
          `<strong>${stock.symbol} · ${tfNames[tf] || tf}</strong>` +
          `<span class="muted">${fmtBarDate(bar.date)}</span>` +
          `<span>O <strong>${fmtPrice(bar.o, ccy, locale)}</strong></span>` +
          `<span>H <strong style="color:var(--green);">${fmtPrice(bar.h, ccy, locale)}</strong></span>` +
          `<span>L <strong style="color:var(--red);">${fmtPrice(bar.l, ccy, locale)}</strong></span>` +
          `<span>C <strong style="color:${cCol};">${fmtPrice(bar.c, ccy, locale)} (${chgPct >= 0 ? "+" : ""}${chgPct.toFixed(1)}%)</strong></span>` +
          `<span class="muted">Body <strong style="color:var(--fg);">${bodyPct}%</strong></span>` +
          volHtml +
          emaHtml +
        `</div>` +
        `<span class="muted" style="font-size:11px;">Wheel/Pinch: Zoom · Drag: Pan · Drag Right Axis / Shift+Wheel: Vertical</span>`;
    };
    renderOhlcBar(latestBar);

    // Filter Demand & Supply zones cleanly
    const visibleZones = typeof o.filterZones === "function" ? o.filterZones(stock, tf, { mode, showTested, allTfs, highlightKey }) : { zones: stock.zones_plot || [], hiddenTested: 0 };
    const zonesList = visibleZones.zones || [];
    const hiddenTested = visibleZones.hiddenTested || 0;

    if (keyStripEl) {
      const testedHint = hiddenTested > 0 && !showTested
        ? `<span style="margin-left:auto;color:var(--accent);font-weight:600;">Showing ${zonesList.length} clean zones (${hiddenTested} tested hidden)</span>`
        : `<span style="margin-left:auto;">Showing ${zonesList.length} zones</span>`;
      const volKey = hasVol
        ? `<span><i class="key-dot" style="background:#22c55e;"></i>Vol ≥1.8× Surge</span>` +
          `<span><i class="key-dot" style="background:#f59e0b;"></i>Vol Stall/Wall · ┄ 20-MA</span>`
        : "";
      keyStripEl.innerHTML =
        `<span><i class="key-dot" style="background:#38bdf8;"></i><strong>Blue/Green</strong> = Buy Zone</span>` +
        `<span><i class="key-dot" style="background:#f43f5e;"></i><strong>Red</strong> = Sell Wall / Target</span>` +
        `<span><strong style="color:var(--fg);">●</strong> Origin</span>` +
        `<span><strong style="color:#38bdf8;">━</strong> EMA20 · <strong style="color:#d946ef;">━</strong> EMA50</span>` +
        volKey +
        testedHint;
    }

    // Create TradingView Lightweight Chart v5
    const chart = LWC.createChart(mountEl, {
      autoSize: true,
      layout: {
        background: { type: LWC.ColorType ? LWC.ColorType.Solid : "solid", color: theme.plotBg },
        textColor: theme.muted,
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
        fontSize: 11,
        panes: {
          separatorColor: theme.border,
          separatorHoverColor: theme.accent,
          enableResize: true,
        },
      },
      grid: {
        vertLines: { color: theme.grid },
        horzLines: { color: theme.grid },
      },
      crosshair: {
        mode: LWC.CrosshairMode ? LWC.CrosshairMode.Normal : 0,
        vertLine: { color: theme.crosshair || "#94a3b8", width: 1, style: LWC.LineStyle ? LWC.LineStyle.Dashed : 2, labelBackgroundColor: theme.pillBg || "#334155" },
        horzLine: { color: theme.crosshair || "#94a3b8", width: 1, style: LWC.LineStyle ? LWC.LineStyle.Dashed : 2, labelBackgroundColor: theme.accent || "#38bdf8" },
      },
      rightPriceScale: {
        borderColor: theme.border,
        autoScale: true,
        scaleMargins: { top: 0.06, bottom: 0.06 },
      },
      timeScale: {
        borderColor: theme.border,
        rightOffset: 6,
        barSpacing: barObjs.length > 90 ? 8 : barObjs.length > 40 ? 12 : 22,
        minBarSpacing: 2,
        fixLeftEdge: false,
        fixRightEdge: false,
        tickMarkFormatter: (time) => {
          const iso = typeof time === "string"
            ? time
            : (time && typeof time === "object"
              ? `${time.year}-${String(time.month).padStart(2, "0")}-${String(time.day).padStart(2, "0")}`
              : "");
          if (!iso) return "";
          if (tf === "Y") return iso.slice(0, 4);
          if (tf === "H") return iso.slice(0, 4) + (Number(iso.slice(5, 7)) <= 6 ? "-H1" : "-H2");
          if (tf === "Q") return iso.slice(0, 4) + "-Q" + (Math.floor((Number(iso.slice(5, 7)) - 1) / 3) + 1);
          const dt = new Date(iso + "T00:00:00Z");
          if (tf === "M") return dt.toLocaleDateString("en-US", { month: "short", year: "2-digit", timeZone: "UTC" });
          return dt.toLocaleDateString("en-US", { day: "2-digit", month: "short", timeZone: "UTC" });
        },
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: true,
      },
      handleScale: {
        axisPressedMouseMove: { time: true, price: true },
        axisDoubleClickReset: { time: true, price: true },
        mouseWheel: true,
        pinch: true,
      },
    });

    const priceFmt = { type: "custom", formatter: (p) => ccy + Number(p).toFixed(2), minMove: 0.01 };
    const volFmt = { type: "custom", formatter: fmtVol, minMove: 1 };

    // Pane 0: Candlesticks + EMAs + Demand/Supply Canvas Primitive
    const candleSeries = chart.addSeries(LWC.CandlestickSeries, {
      upColor: "#22c55e",
      downColor: "#ef4444",
      borderUpColor: "#22c55e",
      borderDownColor: "#ef4444",
      wickUpColor: "#22c55e",
      wickDownColor: "#ef4444",
      priceFormat: priceFmt,
      priceLineVisible: true,
      lastValueVisible: true,
    }, 0);

    candleSeries.setData(barObjs.map((b) => ({ time: b.date, open: b.o, high: b.h, low: b.l, close: b.c })));

    const e20Data = barObjs.filter((b) => b.e20 !== null).map((b) => ({ time: b.date, value: b.e20 }));
    if (e20Data.length) {
      const ema20Series = chart.addSeries(LWC.LineSeries, {
        color: "#38bdf8",
        lineWidth: 1.5,
        priceFormat: priceFmt,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      }, 0);
      ema20Series.setData(e20Data);
    }

    const e50Data = barObjs.filter((b) => b.e50 !== null).map((b) => ({ time: b.date, value: b.e50 }));
    if (e50Data.length) {
      const ema50Series = chart.addSeries(LWC.LineSeries, {
        color: "#d946ef",
        lineWidth: 1.3,
        priceFormat: priceFmt,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      }, 0);
      ema50Series.setData(e50Data);
    }

    if (mode === "advanced" && stock.trade_plan && stock.trade_plan.f1_m) {
      candleSeries.createPriceLine({
        price: Number(stock.trade_plan.f1_m),
        color: "#f59e0b",
        lineWidth: 1,
        lineStyle: LWC.LineStyle ? LWC.LineStyle.Dashed : 2,
        axisLabelVisible: true,
        title: `F1-M ${ccy}${stock.trade_plan.f1_m}`,
      });
    }

    const zonePrimitive = new DemandSupplyZonesPrimitive(zonesList, sortedDates, theme, {
      showLabels,
      highlightKey,
      formatZoneLabel: o.formatZoneLabel,
    });
    candleSeries.attachPrimitive(zonePrimitive);

    // Pane 1: Synchronized VSA Volume Histogram + 20-bar Volume MA dotted line
    if (hasVol) {
      const volSeries = chart.addSeries(LWC.HistogramSeries, {
        color: "rgba(34, 197, 94, 0.72)",
        priceFormat: volFmt,
        priceLineVisible: false,
        lastValueVisible: true,
        autoscaleInfoProvider: (original) => {
          const res = original();
          if (res && res.priceRange) res.priceRange.minValue = 0;
          return res;
        },
      }, 1);
      volSeries.setData(barObjs.map((b) => ({ time: b.date, value: b.v, color: b.vCol })));

      const volMaData = barObjs.filter((b) => b.volMa !== null).map((b) => ({ time: b.date, value: Math.round(b.volMa) }));
      if (volMaData.length) {
        const volMaSeries = chart.addSeries(LWC.LineSeries, {
          color: "#f59e0b",
          lineWidth: 1.2,
          lineStyle: LWC.LineStyle ? LWC.LineStyle.Dotted : 1,
          priceFormat: volFmt,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        }, 1);
        volMaSeries.setData(volMaData);
      }

      // Clean TradingView proportions: 73% Price pane, 27% Volume pane
      const panes = chart.panes ? chart.panes() : [];
      if (panes.length >= 2 && typeof panes[0].setStretchFactor === "function") {
        panes[0].setStretchFactor(0.73);
        panes[1].setStretchFactor(0.27);
      }
    }

    // Fit content initially (or last ~95 bars for Daily so candles are immediately crisp and readable!)
    if (tf === "D" && barObjs.length > 95) {
      chart.timeScale().setVisibleLogicalRange({ from: barObjs.length - 95, to: barObjs.length + 4 });
    } else {
      chart.timeScale().fitContent();
    }

    // Update fixed top OHLCV bar smoothly on crosshair move
    chart.subscribeCrosshairMove((param) => {
      if (!param || !param.time) {
        renderOhlcBar(latestBar);
        return;
      }
      const iso = typeof param.time === "string"
        ? param.time
        : `${param.time.year}-${String(param.time.month).padStart(2, "0")}-${String(param.time.day).padStart(2, "0")}`;
      const bar = barByDate.get(iso);
      renderOhlcBar(bar || latestBar);
    });

    // Helper: read/write Pane 0 vertical price range (works seamlessly for 2-finger vertical pinch & Shift+Wheel!)
    const priceScale = candleSeries.priceScale();
    // Dynamically park "Auto ↺" cleanly left of the right price axis so it never overlaps price/volume labels
    const syncAutoBtnPos = () => {
      try {
        const psW = priceScale && typeof priceScale.width === "function" ? priceScale.width() : 0;
        if (psW > 20) resetBtn.style.right = `${Math.round(psW) + 12}px`;
      } catch (e) {}
    };
    requestAnimationFrame(syncAutoBtnPos);
    const getVisiblePriceBounds = () => {
      if (priceScale && typeof priceScale.getVisibleRange === "function") {
        const r = priceScale.getVisibleRange();
        if (r && Number.isFinite(r.from) && Number.isFinite(r.to) && r.to > r.from) return r;
      }
      const lr = chart.timeScale().getVisibleLogicalRange();
      const i0 = lr ? Math.max(0, Math.floor(lr.from)) : 0;
      const i1 = lr ? Math.min(barObjs.length - 1, Math.ceil(lr.to)) : barObjs.length - 1;
      let lo = Infinity, hi = -Infinity;
      for (let i = i0; i <= i1; i++) {
        if (barObjs[i].l < lo) lo = barObjs[i].l;
        if (barObjs[i].h > hi) hi = barObjs[i].h;
      }
      if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi <= lo) return null;
      const pad = (hi - lo) * 0.08;
      return { from: lo - pad, to: hi + pad };
    };

    const scalePriceVertically = (factor, baseRange) => {
      if (!priceScale || typeof priceScale.setVisibleRange !== "function") return;
      const r = baseRange || getVisiblePriceBounds();
      if (!r) return;
      const mid = (r.from + r.to) / 2;
      const half = Math.max((r.to - r.from) * 0.5 * factor, Math.max(mid * 0.005, 0.25));
      if (typeof priceScale.setAutoScale === "function") priceScale.setAutoScale(false);
      else priceScale.applyOptions({ autoScale: false });
      priceScale.setVisibleRange({ from: Math.max(0.01, mid - half), to: mid + half });
    };

    // 1. Desktop Shift + Mouse Wheel → instant vertical price zoom on canvas
    const onWheel = (ev) => {
      if (!ev.shiftKey) return;
      ev.preventDefault();
      ev.stopPropagation();
      scalePriceVertically(ev.deltaY > 0 ? 1.12 : 0.89, null);
    };
    mountEl.addEventListener("wheel", onWheel, { passive: false, capture: true });

    // 2. Mobile / Trackpad 2-Finger Vertical Pinch → smooth vertical scale (while LWC handles horizontal pinch!)
    let pinchState = null;
    const onTouchStart = (ev) => {
      if (ev.touches.length === 2) {
        const dy0 = Math.abs(ev.touches[0].clientY - ev.touches[1].clientY);
        const dx0 = Math.abs(ev.touches[0].clientX - ev.touches[1].clientX);
        pinchState = { dy0, dx0, baseRange: getVisiblePriceBounds() };
      } else {
        pinchState = null;
      }
    };
    const onTouchMove = (ev) => {
      if (ev.touches.length !== 2 || !pinchState || !pinchState.baseRange) return;
      ev.preventDefault();
      const dy = Math.abs(ev.touches[0].clientY - ev.touches[1].clientY);
      if (pinchState.dy0 >= 24 && dy >= 16 && Math.abs(dy - pinchState.dy0) >= 6) {
        // Spreading fingers vertically (dy > dy0) stretches candles taller (smaller range); pinching compresses
        const factor = Math.max(0.25, Math.min(4.0, pinchState.dy0 / dy));
        scalePriceVertically(factor, pinchState.baseRange);
      }
    };
    const onTouchEnd = (ev) => {
      if (ev.touches.length < 2) pinchState = null;
    };
    mountEl.addEventListener("touchstart", onTouchStart, { passive: true });
    mountEl.addEventListener("touchmove", onTouchMove, { passive: false });
    mountEl.addEventListener("touchend", onTouchEnd, { passive: true });

    // 3. Auto ↺ button resets both vertical auto-scale and horizontal content fit
    const resetView = () => {
      if (priceScale) {
        if (typeof priceScale.setAutoScale === "function") priceScale.setAutoScale(true);
        else priceScale.applyOptions({ autoScale: true });
      }
      if (tf === "D" && barObjs.length > 95) {
        chart.timeScale().setVisibleLogicalRange({ from: barObjs.length - 95, to: barObjs.length + 4 });
      } else {
        chart.timeScale().fitContent();
      }
    };
    resetBtn.addEventListener("click", resetView);

    // Return a Highcharts-compatible destroy() handle so callers work cleanly without churn
    return {
      chart,
      resetView,
      destroy: () => {
        mountEl.removeEventListener("wheel", onWheel, { capture: true });
        mountEl.removeEventListener("touchstart", onTouchStart);
        mountEl.removeEventListener("touchmove", onTouchMove);
        mountEl.removeEventListener("touchend", onTouchEnd);
        resetBtn.removeEventListener("click", resetView);
        try { chart.remove(); } catch (e) {}
        container.innerHTML = "";
      },
    };
  }

  global.TVChartEngine = {
    render: renderTradingViewChart,
    fmtVol,
  };
})(window);
