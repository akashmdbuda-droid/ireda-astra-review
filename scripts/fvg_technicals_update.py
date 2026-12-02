#!/usr/bin/env python3
"""Live IREDA Multi-Timeframe Technical Lab Updater (FVG, AVWAP, Fibonacci, Volume Profile, Bollinger, RSI/MACD).

Replaces the frozen Nov 13 static Astra snapshot with a 100% live, auto-refreshing
technical structure feed for IREDA.NS across Monthly, Weekly, Daily, 60-Min, and 15-Min,
plus separate Nifty 50 (^NSEI) benchmark and Nifty PSE (^CNXPSE) sector health.

Zero external dependencies (Python 3 stdlib only). Sanitized market-only output.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_FILE = REPO_ROOT / "fvg_technicals_state.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def fetch_yahoo(symbol: str, range_str: str, interval: str) -> list[dict[str, Any]]:
    enc = urllib.parse.quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?range={range_str}&interval={interval}&includePrePost=false"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    res = raw["chart"]["result"][0]
    meta = res.get("meta") or {}
    exch_tz = dt.timezone(dt.timedelta(seconds=int(meta.get("gmtoffset") or 19800)))
    ts_list = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    opens, highs, lows, closes, vols = q["open"], q["high"], q["low"], q["close"], q["volume"]
    is_intraday = interval.endswith("m") or interval.endswith("h")
    meta_px = meta.get("regularMarketPrice")
    meta_hi = meta.get("regularMarketDayHigh")
    meta_lo = meta.get("regularMarketDayLow")
    meta_vol = meta.get("regularMarketVolume")
    meta_t = meta.get("regularMarketTime")
    meta_d = dt.datetime.fromtimestamp(meta_t, exch_tz).strftime("%Y-%m-%d") if meta_t else None

    bars: list[dict[str, Any]] = []
    n_ts = len(ts_list)
    for i, (ts, o, h, l, c, v) in enumerate(zip(ts_list, opens, highs, lows, closes, vols)):
        t_ist = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).astimezone(IST)
        lbl = t_ist.strftime("%Y-%m-%d %H:%M") if is_intraday else t_ist.strftime("%Y-%m-%d")
        if interval == "1d" and i == n_ts - 1 and c is None and meta_px and meta_d == lbl:
            c = meta_px
            o = o if o is not None else c
            h = h if h is not None else (meta_hi or c)
            l = l if l is not None else (meta_lo or c)
            v = v or meta_vol or 0
        if None in (o, h, l, c) or o <= 0 or h <= 0 or l <= 0 or c <= 0:
            continue
        o_f, h_f, l_f, c_f = float(o), float(h), float(l), float(c)
        bars.append({
            "t": int(ts) * 1000,
            "d": lbl,
            "o": round(o_f, 2),
            "h": round(max(h_f, o_f, c_f), 2),
            "l": round(min(l_f, o_f, c_f), 2),
            "c": round(c_f, 2),
            "v": int(v or 0),
        })
    if interval == "1d" and bars and meta_px and meta_d and float(meta_px) > 0:
        mp = float(meta_px)
        mh = float(meta_hi) if meta_hi and float(meta_hi) > 0 else mp
        ml = float(meta_lo) if meta_lo and float(meta_lo) > 0 else mp
        mv = int(meta_vol or 0)
        if meta_d > bars[-1]["d"]:
            bars.append({"t": int(meta_t) * 1000, "d": meta_d, "o": round(mp, 2), "h": round(max(mh, mp), 2), "l": round(min(ml, mp), 2), "c": round(mp, 2), "v": mv})
        elif meta_d == bars[-1]["d"]:
            bars[-1]["c"] = round(mp, 2)
            bars[-1]["h"] = round(max(bars[-1]["h"], mh, mp), 2)
            bars[-1]["l"] = round(min(bars[-1]["l"], ml, mp), 2)
            bars[-1]["v"] = max(bars[-1]["v"], mv)
    # Deduplicate by label keeping latest
    dedup: dict[str, dict[str, Any]] = {}
    for b in bars:
        dedup[b["d"]] = b
    return list(dedup.values())


def resample_bars(bars: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for b in bars:
        day = dt.date.fromisoformat(b["d"][:10])
        if mode == "W":
            iso = day.isocalendar()
            key = f"{iso.year}-W{iso.week:02d}"
        else:
            key = f"{day.year}-{day.month:02d}"
        buckets.setdefault(key, []).append(b)
    out: list[dict[str, Any]] = []
    for k in sorted(buckets.keys()):
        g = buckets[k]
        out.append({
            "t": g[-1]["t"],
            "d": g[-1]["d"][:10],
            "o": g[0]["o"],
            "h": round(max(x["h"] for x in g), 2),
            "l": round(min(x["l"] for x in g), 2),
            "c": g[-1]["c"],
            "v": sum(x["v"] for x in g),
        })
    return out


def calc_ema(vals: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if len(vals) < period:
        return out
    sma = sum(vals[:period]) / period
    out[period - 1] = round(sma, 2)
    k = 2.0 / (period + 1)
    prev = sma
    for i in range(period, len(vals)):
        prev = vals[i] * k + prev * (1.0 - k)
        out[i] = round(prev, 2)
    return out


def calc_sma(vals: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if len(vals) < period:
        return out
    s = sum(vals[:period])
    out[period - 1] = round(s / period, 2)
    for i in range(period, len(vals)):
        s += vals[i] - vals[i - period]
        out[i] = round(s / period, 2)
    return out


def calc_bb(vals: list[float], period: int = 20, mult: float = 2.0) -> tuple[list[float | None], list[float | None], list[float | None]]:
    up: list[float | None] = [None] * len(vals)
    mid: list[float | None] = [None] * len(vals)
    lo: list[float | None] = [None] * len(vals)
    if len(vals) < period:
        return up, mid, lo
    for i in range(period - 1, len(vals)):
        win = vals[i - period + 1 : i + 1]
        m = sum(win) / period
        sd = math.sqrt(sum((x - m) ** 2 for x in win) / period)
        mid[i] = round(m, 2)
        up[i] = round(m + mult * sd, 2)
        lo[i] = round(m - mult * sd, 2)
    return up, mid, lo


def calc_rsi(vals: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if len(vals) <= period:
        return out
    gains, losses = [], []
    for i in range(1, period + 1):
        d = vals[i] - vals[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    ag = sum(gains) / period
    al = sum(losses) / period
    out[period] = round(100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al), 1)
    for i in range(period + 1, len(vals)):
        d = vals[i] - vals[i - 1]
        ag = (ag * (period - 1) + max(d, 0.0)) / period
        al = (al * (period - 1) + max(-d, 0.0)) / period
        out[i] = round(100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al), 1)
    return out


def calc_macd(vals: list[float]) -> dict[str, float | None]:
    e12 = calc_ema(vals, 12)
    e26 = calc_ema(vals, 26)
    macd_line = [round(a - b, 2) if (a is not None and b is not None) else None for a, b in zip(e12, e26)]
    valid = [x for x in macd_line if x is not None]
    if len(valid) < 9:
        return {"macd": valid[-1] if valid else None, "signal": None, "hist": None}
    sig = calc_ema(valid, 9)
    m_v = valid[-1]
    s_v = sig[-1]
    return {"macd": m_v, "signal": s_v, "hist": round(m_v - s_v, 2) if s_v is not None else None}


def detect_fvgs(bars: list[dict[str, Any]], min_gap_pct: float = 0.25) -> list[dict[str, Any]]:
    """ICT / Smart-Money 3-candle Fair Value Gap detector with causal mitigation tracking."""
    fvgs: list[dict[str, Any]] = []
    n = len(bars)
    for i in range(2, n):
        b0, b1, b2 = bars[i - 2], bars[i - 1], bars[i]
        kind = None
        low_px = high_px = 0.0
        if b2["l"] > b0["h"]:
            gap_pct = (b2["l"] - b0["h"]) / b0["h"] * 100.0
            if gap_pct >= min_gap_pct:
                kind, low_px, high_px = "BULLISH", b0["h"], b2["l"]
        elif b2["h"] < b0["l"]:
            gap_pct = (b0["l"] - b2["h"]) / b0["l"] * 100.0
            if gap_pct >= min_gap_pct:
                kind, low_px, high_px = "BEARISH", b2["h"], b0["l"]
        if not kind:
            continue

        gap_size = max(high_px - low_px, 0.01)
        filled_pct = 0.0
        status = "ACTIVE"
        filled_date = None
        for j in range(i + 1, n):
            bj = bars[j]
            if kind == "BULLISH":
                if bj["l"] <= low_px:
                    filled_pct = 100.0
                    status = "FILLED"
                    filled_date = bj["d"]
                    break
                elif bj["l"] < high_px:
                    pen = (high_px - bj["l"]) / gap_size * 100.0
                    filled_pct = max(filled_pct, min(99.0, pen))
                    status = "PARTIAL"
            else:
                if bj["h"] >= high_px:
                    filled_pct = 100.0
                    status = "FILLED"
                    filled_date = bj["d"]
                    break
                elif bj["h"] > low_px:
                    pen = (bj["h"] - low_px) / gap_size * 100.0
                    filled_pct = max(filled_pct, min(99.0, pen))
                    status = "PARTIAL"

        fvgs.append({
            "kind": kind,
            "date": b1["d"],
            "t": b1["t"],
            "low": round(low_px, 2),
            "high": round(high_px, 2),
            "mid": round((low_px + high_px) / 2.0, 2),
            "size_pct": round(gap_size / ((low_px + high_px) / 2.0) * 100.0, 2),
            "status": status,
            "filled_pct": round(filled_pct, 1),
            "filled_date": filled_date,
        })
    return fvgs


def calc_avwap_series(bars: list[dict[str, Any]], anchor_idx: int) -> list[float | None]:
    out: list[float | None] = [None] * len(bars)
    if anchor_idx < 0 or anchor_idx >= len(bars):
        return out
    cum_pv = 0.0
    cum_v = 0.0
    for i in range(anchor_idx, len(bars)):
        b = bars[i]
        tp = (b["h"] + b["l"] + b["c"]) / 3.0
        v = max(1, b["v"])
        cum_pv += tp * v
        cum_v += v
        out[i] = round(cum_pv / cum_v, 2)
    return out


def calc_volume_profile(bars: list[dict[str, Any]], bins: int = 24) -> dict[str, Any]:
    if not bars:
        return {"poc": None, "vah": None, "val": None, "bins": []}
    lo = min(b["l"] for b in bars)
    hi = max(b["h"] for b in bars)
    step = max((hi - lo) / bins, 0.05)
    vol_bins = [0.0] * bins
    for b in bars:
        tp = (b["h"] + b["l"] + b["c"]) / 3.0
        idx = min(bins - 1, max(0, int((tp - lo) / step)))
        vol_bins[idx] += max(1, b["v"])
    tot_v = sum(vol_bins) or 1.0
    poc_i = max(range(bins), key=lambda i: vol_bins[i])
    poc = round(lo + (poc_i + 0.5) * step, 2)

    # 70% Value Area expanding outward from POC
    va_set = {poc_i}
    va_vol = vol_bins[poc_i]
    l_ptr, r_ptr = poc_i - 1, poc_i + 1
    while va_vol / tot_v < 0.70 and (l_ptr >= 0 or r_ptr < bins):
        lv = vol_bins[l_ptr] if l_ptr >= 0 else -1
        rv = vol_bins[r_ptr] if r_ptr < bins else -1
        if rv >= lv and r_ptr < bins:
            va_set.add(r_ptr)
            va_vol += rv
            r_ptr += 1
        elif l_ptr >= 0:
            va_set.add(l_ptr)
            va_vol += lv
            l_ptr -= 1
        else:
            break
    val = round(lo + min(va_set) * step, 2)
    vah = round(lo + (max(va_set) + 1) * step, 2)
    return {"poc": poc, "vah": vah, "val": val, "window_bars": len(bars)}


def calc_fib_levels(low_px: float, high_px: float, low_date: str, high_date: str, label: str) -> dict[str, Any]:
    diff = high_px - low_px
    levels = [
        {"ratio": "0.0% (High)", "price": round(high_px, 2)},
        {"ratio": "23.6%", "price": round(high_px - 0.236 * diff, 2)},
        {"ratio": "38.2%", "price": round(high_px - 0.382 * diff, 2)},
        {"ratio": "50.0% (Equilibrium)", "price": round(high_px - 0.500 * diff, 2)},
        {"ratio": "61.8% (Golden Pocket)", "price": round(high_px - 0.618 * diff, 2)},
        {"ratio": "78.6% (Deep Retrace)", "price": round(high_px - 0.786 * diff, 2)},
        {"ratio": "100.0% (Low)", "price": round(low_px, 2)},
        {"ratio": "127.2% Ext", "price": round(high_px + 0.272 * diff, 2)},
        {"ratio": "161.8% Ext", "price": round(high_px + 0.618 * diff, 2)},
    ]
    return {"label": label, "low": round(low_px, 2), "low_date": low_date, "high": round(high_px, 2), "high_date": high_date, "levels": levels}


def detect_trendlines(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Auto-detect clean swing high resistance & swing low support trendlines."""
    n = len(bars)
    if n < 20:
        return []
    win = max(2, min(5, n // 25))
    sh, sl = [], []
    for i in range(win, n - win):
        if all(bars[i]["h"] >= bars[j]["h"] for j in range(i - win, i + win + 1) if j != i):
            sh.append(i)
        if all(bars[i]["l"] <= bars[j]["l"] for j in range(i - win, i + win + 1) if j != i):
            sl.append(i)
    lines: list[dict[str, Any]] = []
    # Latest descending resistance connecting last two lower swing highs
    for k in range(len(sh) - 1, 0, -1):
        i2, i1 = sh[k], sh[k - 1]
        if bars[i2]["h"] < bars[i1]["h"] and (i2 - i1) >= 4:
            slope = (bars[i2]["h"] - bars[i1]["h"]) / (i2 - i1)
            now_y = round(bars[i1]["h"] + slope * (n - 1 - i1), 2)
            lines.append({
                "kind": "res", "label": "Swing Resistance TL",
                "t1": bars[i1]["t"], "y1": bars[i1]["h"], "d1": bars[i1]["d"],
                "t2": bars[n - 1]["t"], "y2": now_y, "d2": bars[n - 1]["d"],
            })
            break
    # Latest ascending support connecting last two higher swing lows
    for k in range(len(sl) - 1, 0, -1):
        i2, i1 = sl[k], sl[k - 1]
        if bars[i2]["l"] > bars[i1]["l"] and (i2 - i1) >= 3:
            slope = (bars[i2]["l"] - bars[i1]["l"]) / (i2 - i1)
            now_y = round(bars[i1]["l"] + slope * (n - 1 - i1), 2)
            lines.append({
                "kind": "sup", "label": "Swing Support TL",
                "t1": bars[i1]["t"], "y1": bars[i1]["l"], "d1": bars[i1]["d"],
                "t2": bars[n - 1]["t"], "y2": now_y, "d2": bars[n - 1]["d"],
            })
            break
    return lines


def summarize_tf(name: str, bars: list[dict[str, Any]], limit: int, min_gap_pct: float) -> dict[str, Any]:
    closes = [b["c"] for b in bars]
    e20 = calc_ema(closes, 20)
    e50 = calc_ema(closes, 50)
    e200 = calc_ema(closes, 200)
    bb_up, bb_mid, bb_lo = calc_bb(closes, 20, 2.0)
    rsi = calc_rsi(closes, 14)
    macd = calc_macd(closes)
    fvgs = detect_fvgs(bars, min_gap_pct=min_gap_pct)

    last_c = closes[-1]
    f_val, s_val = e20[-1], e50[-1]
    if f_val is not None and s_val is not None:
        if last_c >= f_val and last_c >= s_val:
            posture = "ABOVE_FAST_AND_SLOW_MA"
        elif last_c < f_val and last_c >= s_val:
            posture = "BELOW_FAST_ABOVE_SLOW_MA"
        elif last_c >= f_val and last_c < s_val:
            posture = "ABOVE_FAST_BELOW_SLOW_MA"
        else:
            posture = "BELOW_FAST_AND_SLOW_MA"
    elif f_val is not None:
        posture = "ABOVE_FAST_MA" if last_c >= f_val else "BELOW_FAST_MA"
    else:
        posture = "INSUFFICIENT_HISTORY"

    active_fvgs = [f for f in fvgs if f["status"] in ("ACTIVE", "PARTIAL")]
    filled_fvgs = [f for f in fvgs if f["status"] == "FILLED"]

    # Trim chart slice
    st = max(0, len(bars) - limit)
    sliced = bars[st:]
    first_t = sliced[0]["t"]
    # Anchored VWAP from lowest low in visible window
    low_i = min(range(len(sliced)), key=lambda i: sliced[i]["l"])
    avwap_low = calc_avwap_series(sliced, low_i)
    high_i = max(range(len(sliced)), key=lambda i: sliced[i]["h"])
    avwap_high = calc_avwap_series(sliced, high_i)

    vp = calc_volume_profile(sliced[-120:] if len(sliced) > 30 else sliced)
    fib = calc_fib_levels(sliced[low_i]["l"], sliced[high_i]["h"], sliced[low_i]["d"], sliced[high_i]["d"], f"{name.title()} Swing")
    tls = detect_trendlines(sliced)

    packed = [
        [
            bars[i]["t"], bars[i]["d"], bars[i]["o"], bars[i]["h"], bars[i]["l"], bars[i]["c"], bars[i]["v"],
            e20[i], e50[i], e200[i], bb_up[i], bb_lo[i], rsi[i],
            avwap_low[i - st], avwap_high[i - st],
        ]
        for i in range(st, len(bars))
    ]

    return {
        "name": name,
        "bar_count": len(bars),
        "last_date": bars[-1]["d"],
        "close": last_c,
        "chg_pct": round((last_c / closes[-2] - 1.0) * 100.0, 2) if len(closes) >= 2 else 0.0,
        "posture": posture,
        "ema20": e20[-1], "ema50": e50[-1], "ema200": e200[-1],
        "bb_upper": bb_up[-1], "bb_mid": bb_mid[-1], "bb_lower": bb_lo[-1],
        "rsi14": rsi[-1],
        "macd": macd,
        "avwap_low": {"anchor_date": sliced[low_i]["d"], "anchor_px": sliced[low_i]["l"], "value": avwap_low[-1]},
        "avwap_high": {"anchor_date": sliced[high_i]["d"], "anchor_px": sliced[high_i]["h"], "value": avwap_high[-1]},
        "volume_profile": vp,
        "fibonacci": fib,
        "trendlines": tls,
        "fvg_counts": {
            "active_bull": sum(1 for f in active_fvgs if f["kind"] == "BULLISH"),
            "active_bear": sum(1 for f in active_fvgs if f["kind"] == "BEARISH"),
            "filled_total": len(filled_fvgs),
        },
        "active_fvgs": [f for f in active_fvgs if f["t"] >= first_t][-16:],
        "filled_fvgs": [f for f in filled_fvgs if f["t"] >= first_t][-12:],
        "bars": packed,
    }


def fetch_index_context(sym: str, label: str) -> dict[str, Any]:
    try:
        bars = fetch_yahoo(sym, "1y", "1d")
        c = [b["c"] for b in bars]
        e20, e50, e200 = calc_ema(c, 20)[-1], calc_ema(c, 50)[-1], calc_ema(c, 200)[-1]
        rsi = calc_rsi(c, 14)[-1]
        last = c[-1]
        chg = round((last / c[-2] - 1.0) * 100.0, 2) if len(c) >= 2 else 0.0
        posture = "BULLISH" if (e20 and e50 and last >= e20 and last >= e50) else ("BEARISH" if (e20 and e50 and last < e20 and last < e50) else "MIXED")
        return {"symbol": sym, "label": label, "last": last, "chg_pct": chg, "last_date": bars[-1]["d"], "ema20": e20, "ema50": e50, "ema200": e200, "rsi14": rsi, "posture": posture}
    except Exception as exc:
        return {"symbol": sym, "label": label, "error": str(exc), "posture": "UNAVAILABLE"}


def main() -> None:
    t0 = time.time()
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_ist = now_utc.astimezone(IST)

    d_bars = fetch_yahoo("IREDA.NS", "5y", "1d")
    m_bars = resample_bars(d_bars, "M")
    w_bars = resample_bars(d_bars, "W")
    h1_bars = fetch_yahoo("IREDA.NS", "60d", "60m")
    m15_bars = fetch_yahoo("IREDA.NS", "5d", "15m")

    tfs = {
        "monthly": summarize_tf("monthly", m_bars, 40, min_gap_pct=0.8),
        "weekly": summarize_tf("weekly", w_bars, 110, min_gap_pct=0.5),
        "daily": summarize_tf("daily", d_bars, 150, min_gap_pct=0.35),
        "60m": summarize_tf("60m", h1_bars, 140, min_gap_pct=0.25),
        "15m": summarize_tf("15m", m15_bars, 120, min_gap_pct=0.18),
    }

    # Explicit Oct 26 -> Nov High active swing Fibonacci for IREDA Daily
    recent_d = [b for b in d_bars if b["d"] >= "2026-10-01"]
    if recent_d:
        r_lo = min(recent_d, key=lambda b: b["l"])
        r_hi = max(recent_d, key=lambda b: b["h"])
        active_swing_fib = calc_fib_levels(r_lo["l"], r_hi["h"], r_lo["d"], r_hi["d"], "Active Oct–Nov 2026 Swing")
    else:
        active_swing_fib = tfs["daily"]["fibonacci"]

    bench = fetch_index_context("^NSEI", "Nifty 50 Benchmark")
    sector = fetch_index_context("^CNXPSE", "Nifty PSE Sector")

    d_tf = tfs["daily"]
    cmp_val = d_tf["close"]
    nearest_bull_fvg = next((f for f in reversed(d_tf["active_fvgs"]) if f["kind"] == "BULLISH" and f["high"] <= cmp_val * 1.01), None)
    nearest_bear_fvg = next((f for f in d_tf["active_fvgs"] if f["kind"] == "BEARISH" and f["low"] >= cmp_val * 0.99), None)

    bull_tfs = sum(1 for k in ("monthly", "weekly", "daily", "60m") if "ABOVE_FAST_AND_SLOW" in tfs[k]["posture"] or tfs[k]["posture"] == "ABOVE_FAST_MA")

    payload = {
        "schema_version": "fvg-technicals-v1",
        "instrument": "IREDA.NS",
        "provider": "Yahoo Finance Live (Auto-Updated via GitHub Actions)",
        "updated_at_ist": now_ist.strftime("%Y-%m-%d %H:%M IST"),
        "updated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": round(time.time() - t0, 1),
        "sanitized_market_only": True,
        "snapshot": {
            "cmp": cmp_val,
            "chg_pct": d_tf["chg_pct"],
            "last_date": d_tf["last_date"],
            "rsi14": d_tf["rsi14"],
            "macd_hist": d_tf["macd"]["hist"],
            "avwap_rally_low": d_tf["avwap_low"]["value"],
            "poc_120d": d_tf["volume_profile"]["poc"],
            "vah_120d": d_tf["volume_profile"]["vah"],
            "val_120d": d_tf["volume_profile"]["val"],
            "bullish_tfs_of_4": bull_tfs,
            "nearest_bull_fvg": nearest_bull_fvg,
            "nearest_bear_fvg": nearest_bear_fvg,
            "active_bull_fvgs_d": d_tf["fvg_counts"]["active_bull"],
            "active_bear_fvgs_d": d_tf["fvg_counts"]["active_bear"],
        },
        "market_context": {"benchmark": bench, "sector": sector},
        "active_swing_fib": active_swing_fib,
        "timeframes": tfs,
    }

    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"IREDA FVG/Technicals update complete in {payload['elapsed_sec']}s | "
        f"CMP: Rs {cmp_val} ({d_tf['chg_pct']:+.2f}%) | Daily Active FVGs: "
        f"{d_tf['fvg_counts']['active_bull']} Bull / {d_tf['fvg_counts']['active_bear']} Bear | "
        f"AVWAP(Low): Rs {d_tf['avwap_low']['value']} | POC: Rs {d_tf['volume_profile']['poc']} | "
        f"Size: {OUT_FILE.stat().st_size / 1024:.1f} KB"
    )


if __name__ == "__main__":
    main()
