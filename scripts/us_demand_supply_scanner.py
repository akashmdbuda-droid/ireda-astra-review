#!/usr/bin/env python3
"""US Stocks Top-Down Demand & Supply Swing Scanner + Walk-Forward Backtester.

Dedicated separate market module covering 30 high-liquidity US swing leaders
(NVDA, MU, AAPL, GOOGL, MSFT, AMZN, META, TSLA, AMD, AVGO, TSM, PLTR, etc.)
in USD ($) using the exact Ankur Agarwal 6-timeframe Demand & Supply engine.

Zero external dependencies (Python 3 stdlib only). Does NOT modify or disturb
the Indian Nifty 50 / IREDA scanner files.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

# Reuse battle-tested pure math helpers from the India scanner without modifying it
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import demand_supply_scanner as ds  # noqa: E402

REPO_ROOT = SCRIPT_DIR.parent
OUT_FILE = REPO_ROOT / "us_demand_supply_state.json"
US_LEDGER_FILE = REPO_ROOT / "us_swing_ledger.jsonl"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
US_ET = dt.timezone(dt.timedelta(hours=-5))  # Standard Eastern Time (Nov-Mar)

# 30 Liquid US Swing Leaders: (symbol, [yahoo_candidates], name, sector, group)
US_UNIVERSE: list[tuple[str, list[str], str, str, str]] = [
    # --- AI & Semiconductors (User Focus) ---
    ("NVDA", ["NVDA"], "NVIDIA Corp", "AI & Semiconductors", "AI_SEMI"),
    ("MU", ["MU"], "Micron Technology", "AI & Semiconductors", "AI_SEMI"),
    ("AMD", ["AMD"], "Advanced Micro Devices", "AI & Semiconductors", "AI_SEMI"),
    ("AVGO", ["AVGO"], "Broadcom Inc", "AI & Semiconductors", "AI_SEMI"),
    ("TSM", ["TSM"], "TSMC (ADR)", "AI & Semiconductors", "AI_SEMI"),
    ("ARM", ["ARM"], "Arm Holdings", "AI & Semiconductors", "AI_SEMI"),
    ("ASML", ["ASML"], "ASML Holding", "AI & Semiconductors", "AI_SEMI"),
    ("QCOM", ["QCOM"], "Qualcomm Inc", "AI & Semiconductors", "AI_SEMI"),
    ("INTC", ["INTC"], "Intel Corp", "AI & Semiconductors", "AI_SEMI"),
    ("SMCI", ["SMCI"], "Super Micro Computer", "AI & Semiconductors", "AI_SEMI"),

    # --- Magnificent 7 & Big Tech ---
    ("AAPL", ["AAPL"], "Apple Inc", "Big Tech", "BIG_TECH"),
    ("GOOGL", ["GOOGL"], "Alphabet (Google)", "Big Tech", "BIG_TECH"),
    ("MSFT", ["MSFT"], "Microsoft Corp", "Big Tech", "BIG_TECH"),
    ("AMZN", ["AMZN"], "Amazon.com Inc", "Big Tech", "BIG_TECH"),
    ("META", ["META"], "Meta Platforms", "Big Tech", "BIG_TECH"),
    ("TSLA", ["TSLA"], "Tesla Inc", "Big Tech", "BIG_TECH"),
    ("NFLX", ["NFLX"], "Netflix Inc", "Big Tech", "BIG_TECH"),

    # --- Cloud, AI Software & Platforms ---
    ("PLTR", ["PLTR"], "Palantir Technologies", "Cloud & Software", "CLOUD_SW"),
    ("ORCL", ["ORCL"], "Oracle Corp", "Cloud & Software", "CLOUD_SW"),
    ("CRM", ["CRM"], "Salesforce Inc", "Cloud & Software", "CLOUD_SW"),
    ("NOW", ["NOW"], "ServiceNow Inc", "Cloud & Software", "CLOUD_SW"),
    ("UBER", ["UBER"], "Uber Technologies", "Cloud & Software", "CLOUD_SW"),

    # --- Blue-Chip Financials, Healthcare & Consumer ---
    ("JPM", ["JPM"], "JPMorgan Chase", "Financials", "BLUE_CHIP"),
    ("GS", ["GS"], "Goldman Sachs", "Financials", "BLUE_CHIP"),
    ("LLY", ["LLY"], "Eli Lilly & Co", "Healthcare", "BLUE_CHIP"),
    ("UNH", ["UNH"], "UnitedHealth Group", "Healthcare", "BLUE_CHIP"),
    ("COST", ["COST"], "Costco Wholesale", "Consumer & Retail", "BLUE_CHIP"),
    ("WMT", ["WMT"], "Walmart Inc", "Consumer & Retail", "BLUE_CHIP"),

    # --- Core US Benchmark ETFs ---
    ("QQQ", ["QQQ"], "Invesco QQQ (Nasdaq 100)", "US Index ETFs", "US_ETF"),
    ("SPY", ["SPY"], "SPDR S&P 500 ETF", "US Index ETFs", "US_ETF"),
]


def compute_us_closing_forecast(
    sym: str,
    cmp_val: float,
    d_bars: list[dict[str, Any]],
    m_bars: list[dict[str, Any]],
    emas: dict[str, float | None],
    best_dz: dict[str, Any] | None,
    trade_plan: dict[str, Any] | None,
) -> dict[str, Any]:
    now_et = dt.datetime.now(US_ET)
    after_close = now_et.hour >= 16
    start_day = now_et.date() + dt.timedelta(days=1) if after_close else now_et.date()
    while start_day.weekday() >= 5:
        start_day += dt.timedelta(days=1)

    week_end = start_day + dt.timedelta(days=(4 - start_day.weekday()))
    m_end = ds._month_end(start_day)
    next_m_start = m_end + dt.timedelta(days=1)
    next_m_end = ds._month_end(next_m_start)
    q_end_month = ((start_day.month - 1) // 3 + 1) * 3
    q_end = ds._month_end(dt.date(start_day.year, q_end_month, 1))

    days_left_week = max(1, ds._count_weekdays(start_day, week_end))
    days_left_month = max(1, ds._count_weekdays(start_day, m_end))
    days_left_quarter = max(1, ds._count_weekdays(start_day, q_end))
    next_month_sessions = max(18, ds._count_weekdays(next_m_start, next_m_end))

    trs: list[float] = []
    rets: list[float] = []
    for i in range(1, len(d_bars)):
        pc = d_bars[i - 1]["c"]
        h, l, c = d_bars[i]["h"], d_bars[i]["l"], d_bars[i]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        if pc > 0 and c > 0:
            rets.append(math.log(c / pc))
    atr14 = round(sum(trs[-14:]) / max(1, min(14, len(trs))), 2) if trs else round(cmp_val * 0.025, 2)
    recent_rets = rets[-60:] if len(rets) >= 15 else rets
    if len(recent_rets) >= 2:
        mu = sum(recent_rets) / len(recent_rets)
        sigma_d = math.sqrt(sum((r - mu) ** 2 for r in recent_rets) / (len(recent_rets) - 1))
    else:
        sigma_d = 0.022
    sigma_d = max(0.008, min(0.08, sigma_d))

    cur_m = m_bars[-1]
    m_open, m_high, m_low, m_close = cur_m["o"], cur_m["h"], cur_m["l"], cur_m["c"]
    m_rng = max(m_high - m_low, 0.01)
    m_body_pct = round(abs(m_close - m_open) / m_rng * 100.0, 1)
    m_bull = m_close >= m_open
    min_erc55_close = round(m_open + 0.55 * m_rng, 2)
    strong_erc70_close = round(m_open + 0.70 * m_rng, 2)

    w_floor = round(best_dz["distal"], 2) if best_dz else round(cmp_val * 0.90, 2)
    w_prox = round(best_dz["proximal"], 2) if best_dz else round(cmp_val * 0.95, 2)
    f1_m = round(trade_plan["f1_m"], 2) if (trade_plan and trade_plan.get("f1_m")) else None
    t1_px = round(trade_plan["target_1"], 2) if trade_plan else round(cmp_val * 1.15, 2)
    m20 = emas.get("m20")
    w50 = emas.get("w50")
    d20 = emas.get("d20")

    ot_score = 0
    if cmp_val >= w_floor:
        ot_score += 25
    if cmp_val >= (d20 or w_prox):
        ot_score += 15
    if w50 and cmp_val >= w50:
        ot_score += 15
    if m_bull and m_body_pct >= 55.0:
        ot_score += 20
        if m_body_pct >= 70.0:
            ot_score += 5
    if m20 and cmp_val >= m20:
        ot_score += 10
    if f1_m and cmp_val >= f1_m:
        ot_score += 10
    elif f1_m is None and cmp_val >= (m20 or cmp_val):
        ot_score += 10  # Near ATH zone
    ot_score = min(100, ot_score)

    verdict = "OFF_TRACK" if cmp_val < w_floor else ("ON_TRACK" if ot_score >= 70 else "WATCH")
    return {
        "as_of_date": start_day.isoformat(),
        "month_label": start_day.strftime("%b %Y"),
        "next_month_label": next_m_start.strftime("%b %Y"),
        "days_left_week": days_left_week,
        "days_left_month": days_left_month,
        "days_left_quarter": days_left_quarter,
        "next_month_sessions": next_month_sessions,
        "atr14": atr14,
        "atr14_pct": round(atr14 / cmp_val * 100.0, 2) if cmp_val > 0 else 0.0,
        "sigma_daily_pct": round(sigma_d * 100.0, 2),
        "exp_move_rem_month": round(cmp_val * sigma_d * math.sqrt(days_left_month), 2),
        "exp_move_next_month": round(cmp_val * sigma_d * math.sqrt(next_month_sessions), 2),
        "month_bar": {
            "date": cur_m["d"], "o": round(m_open, 2), "h": round(m_high, 2),
            "l": round(m_low, 2), "c": round(m_close, 2), "body_pct": m_body_pct,
            "bullish": m_bull, "min_erc55_close": min_erc55_close, "strong_erc70_close": strong_erc70_close,
        },
        "on_track_score": ot_score,
        "verdict": verdict,
        "f1_m": f1_m,
        "t1": t1_px,
    }


def analyze_us_stock(item: tuple[str, list[str], str, str, str]) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str | None]:
    sym, candidates, name, sector, group = item
    d_bars: list[dict[str, Any]] | None = None
    m_raw: list[dict[str, Any]] | None = None
    yahoo_sym = candidates[0]
    err_msg = None

    for y_sym in candidates:
        try:
            d_bars = ds.fetch_yahoo(y_sym, "5y", "1d")
            m_raw = ds.fetch_yahoo(y_sym, "max", "1mo")
            yahoo_sym = y_sym
            break
        except Exception as exc:
            err_msg = f"{sym} ({y_sym}): {exc}"

    if not d_bars or len(d_bars) < 60:
        return None, [], err_msg or f"{sym}: insufficient daily bars"

    w_bars = ds.resample_from_bars(d_bars, "W")
    if m_raw and len(m_raw) >= 12:
        m_bars = list(m_raw)
        if m_bars[-1]["d"][:7] == d_bars[-1]["d"][:7]:
            cur_ym = d_bars[-1]["d"][:7]
            cur_days = [b for b in d_bars if b["d"][:7] == cur_ym]
            m_bars[-1] = {
                "d": cur_days[-1]["d"], "o": cur_days[0]["o"],
                "h": max(b["h"] for b in cur_days), "l": min(b["l"] for b in cur_days),
                "c": cur_days[-1]["c"], "v": sum(b["v"] for b in cur_days),
            }
    else:
        m_bars = ds.resample_from_bars(d_bars, "M")

    q_bars = ds.resample_from_bars(m_bars, "Q")
    h_bars = ds.resample_from_bars(m_bars, "H")
    y_bars = ds.resample_from_bars(m_bars, "Y")

    cmp_val = d_bars[-1]["c"]
    prev_c = d_bars[-2]["c"] if len(d_bars) >= 2 else cmp_val
    chg_pct = round((cmp_val / prev_c - 1.0) * 100.0, 2) if prev_c > 0 else 0.0
    ath = round(max(max(b["h"] for b in m_bars), max(b["h"] for b in d_bars)), 2)
    dd_ath = round((cmp_val / ath - 1.0) * 100.0, 1) if ath > 0 else 0.0
    ret_1m = round((cmp_val / d_bars[-22]["c"] - 1.0) * 100.0, 1) if len(d_bars) >= 22 else 0.0
    ret_3m = round((cmp_val / d_bars[-64]["c"] - 1.0) * 100.0, 1) if len(d_bars) >= 64 else 0.0

    d_c = [b["c"] for b in d_bars]
    w_c = [b["c"] for b in w_bars]
    m_c = [b["c"] for b in m_bars]
    q_c = [b["c"] for b in q_bars]
    h_c = [b["c"] for b in h_bars]
    y_c = [b["c"] for b in y_bars]

    d_e20, d_e50, d_e200 = ds.compute_ema(d_c, 20), ds.compute_ema(d_c, 50), ds.compute_ema(d_c, 200)
    w_e20, w_e50 = ds.compute_ema(w_c, 20), ds.compute_ema(w_c, 50)
    m_e20, m_e50 = ds.compute_ema(m_c, 20), ds.compute_ema(m_c, 50)
    q_e20, q_e50 = ds.compute_ema(q_c, 20), ds.compute_ema(q_c, 50)
    h_e20, h_e50 = ds.compute_ema(h_c, 20), ds.compute_ema(h_c, 50)
    y_e20, y_e50 = ds.compute_ema(y_c, 20), ds.compute_ema(y_c, 50)

    all_zones: list[dict[str, Any]] = []
    tf_series = [("Y", y_bars, 48.0), ("H", h_bars, 48.0), ("Q", q_bars, 48.0), ("M", m_bars, 48.0), ("W", w_bars, 50.0), ("D", d_bars[-260:], 52.0)]
    for tf_name, series_bars, min_bp in tf_series:
        all_zones.extend(ds.detect_zones(series_bars, tf_name, min_legout_body_pct=min_bp))

    all_dz = [z for z in all_zones if z["kind"] == "DEMAND"]
    all_sz = [z for z in all_zones if z["kind"] == "SUPPLY"]

    clusters = ds.cluster_htf_demand_zones(all_dz, cmp_val)
    swing_clusters = [c for c in clusters if any(t in ("Y", "H", "Q", "M", "W") for t in c["tfs"])]
    best_dz = swing_clusters[0] if swing_clusters else (clusters[0] if clusters else None)
    deep_dz = next((c for c in swing_clusters if c["htf_count"] >= 2), swing_clusters[1] if len(swing_clusters) > 1 else None)

    valid_sz = [z for z in all_sz if z["distal"] >= cmp_val * 0.99 and z["touches"] <= 2]
    nearest_sz = None
    if valid_sz:
        valid_sz.sort(key=lambda z: (max(0.0, z["proximal"] - cmp_val), -ds.TF_WEIGHT[z["tf"]]))
        ns = valid_sz[0]
        nearest_sz = {
            "tf": ns["tf"], "pattern": ns["pattern"],
            "proximal": ns["proximal"], "distal": ns["distal"],
            "status": ns["status"], "date": ns["legout_date"],
            "dist_pct": round((ns["proximal"] - cmp_val) / cmp_val * 100.0, 1),
            "in_supply": ns["proximal"] <= cmp_val <= ns["distal"] * 1.005,
        }

    f1_m = None
    for b in reversed(m_bars[:-1]):
        if b["h"] > cmp_val * 1.02:
            f1_m = round(b["h"], 2)
            break

    tier = "NO_LOCATION"
    score = 20
    action_note = "No fresh Demand Zone nearby — wait for pullback or follow-up Weekly/Monthly base."
    trade_plan = None

    if best_dz:
        entry_hi = best_dz["proximal"]
        entry_lo = best_dz["distal"]
        stop_loss = round(entry_lo * 0.992, 2)
        risk_abs = max(entry_hi - stop_loss, cmp_val * 0.015)
        risk_pct = round(risk_abs / entry_hi * 100.0, 1)

        t1_raw = round(entry_hi + 2.0 * risk_abs, 2)
        t2_raw = round(entry_hi + 3.2 * risk_abs, 2)
        if nearest_sz and nearest_sz["proximal"] > entry_hi * 1.04:
            t1 = round(min(t1_raw, nearest_sz["proximal"] * 0.99), 2)
        else:
            t1 = t1_raw
        t2 = max(t2_raw, round(t1 * 1.06, 2))
        rr_t1 = round((t1 - entry_hi) / risk_abs, 2)
        rr_t2 = round((t2 - entry_hi) / risk_abs, 2)

        score = 30
        score += min(25, best_dz["sync_count"] * 9 + best_dz["htf_count"] * 6)
        score += 18 if best_dz["freshness"] == "FRESH" else (11 if best_dz["freshness"] == "TESTED(1)" else 4)
        score += 15 if best_dz["ach"] == "ATH_BOS" else (11 if best_dz["ach"] == "BOS" else 2)
        if best_dz["has_1red"]:
            score += 8
        above_m20 = (m_e20[-1] is not None and cmp_val >= m_e20[-1])
        above_w20 = (w_e20[-1] is not None and cmp_val >= w_e20[-1])
        ema_stack = (m_e20[-1] is not None and m_e50[-1] is not None and m_e20[-1] > m_e50[-1])
        if ema_stack:
            score += 6
        if above_m20 or above_w20:
            score += 6
        score += 12 if rr_t1 >= 2.5 else (9 if rr_t1 >= 2.0 else (5 if rr_t1 >= 1.5 else 0))
        if nearest_sz and nearest_sz["in_supply"] and best_dz["dist_pct"] > 4.0:
            score -= 14
        if risk_pct > 16.0:
            score -= 10
        score = max(10, min(99, score))

        trade_plan = {
            "entry_high": entry_hi, "entry_low": entry_lo, "stop_loss": stop_loss,
            "target_1": t1, "target_2": t2, "risk_pct": risk_pct,
            "rr_t1": rr_t1, "rr_t2": rr_t2, "f1_m": f1_m,
        }
        dist_p = best_dz["dist_pct"]
        in_sup = bool(nearest_sz and nearest_sz["in_supply"])

        if dist_p <= 4.5 and score >= 60 and risk_pct <= 18.0:
            tier = "ACTIONABLE_NOW"
            if dist_p <= 0.0:
                action_note = f"IN DEMAND ZONE ({best_dz['sync_label']}): Watch bullish Daily close > ${entry_hi} · SL ${stop_loss}"
            else:
                action_note = f"NEAR ZONE (+{dist_p:.1f}% above {best_dz['sync_label']}): Limit ladder ${entry_lo}–${entry_hi} · SL ${stop_loss}"
        elif in_sup and dist_p > 4.5:
            tier = "IN_SUPPLY_WAIT"
            action_note = f"IN {nearest_sz['tf']}-SUPPLY (${nearest_sz['proximal']}–${nearest_sz['distal']}): Wait for pullback to ${entry_hi} ({best_dz['sync_label']})"
        elif dist_p <= 11.5 and score >= 50:
            tier = "APPROACHING"
            action_note = f"SET ALERT ${entry_hi} (-{dist_p:.1f}% to {best_dz['sync_label']}): Wait for pullback into zone"
        elif dist_p <= 28.0 and (best_dz["htf_count"] >= 1 or (deep_dz and deep_dz["dist_pct"] <= 30.0)):
            tier = "CONFLUENCE_RADAR"
            target_z = deep_dz if (deep_dz and deep_dz["htf_count"] >= 2) else best_dz
            action_note = f"HTF RADAR (-{target_z['dist_pct']:.1f}% to {target_z['sync_label']} ${target_z['distal']}–${target_z['proximal']}): Patient watchlist"
        else:
            tier = "NO_LOCATION"
            action_note = f"Extended (+{dist_p:.1f}% above {best_dz['sync_label']}): No clean entry nearby — wait for pullback"

    def pack_bars(src: list[dict[str, Any]], e20_a: list[float | None], e50_a: list[float | None], limit: int) -> list[list[Any]]:
        st = max(0, len(src) - limit)
        return [[src[i]["d"], src[i]["o"], src[i]["h"], src[i]["l"], src[i]["c"], e20_a[i], e50_a[i], int(src[i].get("v", 0))] for i in range(st, len(src))]

    plot_dz = sorted(
        [z for z in all_dz if z["distal"] < cmp_val * 1.05 and z["proximal"] >= cmp_val * 0.42 and z["touches"] <= 3],
        key=lambda z: (-ds.TF_WEIGHT[z["tf"]], abs(cmp_val - z["proximal"])),
    )[:6]
    plot_sz = sorted(
        [z for z in all_sz if z["distal"] >= cmp_val * 0.97 and z["proximal"] <= cmp_val * 2.15 and z["touches"] <= 3],
        key=lambda z: (abs(z["proximal"] - cmp_val), -ds.TF_WEIGHT[z["tf"]]),
    )[:4]

    zones_plot = [
        {
            "kind": z["kind"], "tf": z["tf"], "pattern": z["pattern"],
            "proximal": z["proximal"], "distal": z["distal"],
            "status": z["status"], "ach": z["ach"],
            "base_date": z.get("base_start_date", z["legout_date"]),
            "date": z["legout_date"], "single_opp": z["single_opp"],
            "proof": z.get("proof", ""),
        }
        for z in (plot_dz + plot_sz)
    ]

    emas = {
        "d20": d_e20[-1], "d50": d_e50[-1], "d200": d_e200[-1],
        "w20": w_e20[-1], "w50": w_e50[-1], "m20": m_e20[-1], "m50": m_e50[-1],
    }
    vol_vsa = ds.compute_volume_story(d_bars, w_bars, emas, best_dz, nearest_sz, "$")
    bt_trades = ds.run_walkforward_backtest(sym, d_bars, w_bars, m_bars)
    closing_forecast = compute_us_closing_forecast(sym, cmp_val, d_bars, m_bars, emas, best_dz, trade_plan)

    rec = {
        "symbol": sym, "yahoo": yahoo_sym, "name": name, "sector": sector, "group": group,
        "currency": "USD", "cmp": cmp_val, "chg_pct": chg_pct, "last_date": d_bars[-1]["d"],
        "ath": ath, "dd_ath_pct": dd_ath, "ret_1m": ret_1m, "ret_3m": ret_3m,
        "emas": emas, "tier": tier, "score": score, "action_note": action_note,
        "best_dz": best_dz, "deep_dz": deep_dz, "nearest_sz": nearest_sz,
        "trade_plan": trade_plan, "vol_vsa": vol_vsa, "closing_forecast": closing_forecast,
        "zones_plot": zones_plot,
        "charts": {
            "Y": pack_bars(y_bars, y_e20, y_e50, 25),
            "H": pack_bars(h_bars, h_e20, h_e50, 36),
            "Q": pack_bars(q_bars, q_e20, q_e50, 44),
            "M": pack_bars(m_bars, m_e20, m_e50, 60),
            "W": pack_bars(w_bars, w_e20, w_e50, 108),
            "D": pack_bars(d_bars, d_e20, d_e50, 140),
        },
    }
    return rec, bt_trades, None


def update_us_forward_ledger(stocks: list[dict[str, Any]], daily_map: dict[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    today = dt.datetime.now(US_ET).date()
    today_str = today.isoformat()
    records: list[dict[str, Any]] = []
    if US_LEDGER_FILE.exists():
        for line in US_LEDGER_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass

    # Grade open watching/active US setups
    for rec in records:
        if rec.get("status") not in ("WATCHING", "ACTIVE"):
            continue
        bars = [b for b in daily_map.get(rec["symbol"], []) if b["d"] > rec["logged_date"]]
        if not bars:
            continue
        if rec["status"] == "WATCHING":
            for b in bars:
                if b["l"] <= rec["entry_high"] and b["l"] >= rec["stop_loss"] and b["c"] > b["o"] and b["c"] >= rec["entry_low"]:
                    rec["status"] = "ACTIVE"
                    rec["triggered_date"] = b["d"]
                    rec["entry_fill"] = round(b["c"], 2)
                    rec["outcome_note"] = f"Triggered on {b['d']} @ ${b['c']:.2f}"
                    break
            if rec["status"] == "WATCHING" and today_str > rec["due_date"]:
                rec["status"] = "EXPIRED"
                rec["outcome_note"] = f"No confirmation tap by {rec['due_date']}"
        if rec["status"] == "ACTIVE":
            trig = rec.get("triggered_date", rec["logged_date"])
            post = [b for b in bars if b["d"] > trig]
            entry_px = rec.get("entry_fill", rec["entry_high"])
            risk = max(entry_px - rec["stop_loss"], 0.05)
            t1_hit = rec.get("t1_hit", False)
            cur_stop = entry_px if t1_hit else rec["stop_loss"]
            for b in post:
                if b["l"] <= cur_stop:
                    rec["status"] = "T1_TRAIL" if t1_hit else "STOP_LOSS"
                    rec["closed_date"] = b["d"]
                    rec["r_mult"] = 1.0 if t1_hit else -1.0
                    rec["outcome_note"] = f"Stopped @ ${cur_stop:.2f} on {b['d']}"
                    break
                if b["h"] >= rec["target_2"]:
                    rec["status"] = "TARGET_2"
                    rec["closed_date"] = b["d"]
                    rec["r_mult"] = 2.5
                    rec["outcome_note"] = f"Hit T2 ${rec['target_2']:.2f} on {b['d']} (+2.5R)"
                    break
                if not t1_hit and b["h"] >= rec["target_1"]:
                    t1_hit = True
                    rec["t1_hit"] = True
                    cur_stop = entry_px
                    rec["outcome_note"] = f"T1 ${rec['target_1']:.2f} hit on {b['d']} — 50% booked, stop -> BE"

    open_syms = {r["symbol"] for r in records if r.get("status") in ("WATCHING", "ACTIVE")}
    slots_left = max(0, 7 - len(open_syms))
    cands = [s for s in stocks if s["tier"] in ("ACTIONABLE_NOW", "APPROACHING") and s.get("trade_plan") and s["symbol"] not in open_syms]
    cands.sort(key=lambda s: (0 if s["tier"] == "ACTIONABLE_NOW" else 1, -s["score"]))
    for s in cands[:slots_left]:
        tp = s["trade_plan"]
        dz = s["best_dz"]
        due = (today + dt.timedelta(days=45)).isoformat()
        records.append({
            "id": f"us_{s['symbol']}_{today_str.replace('-', '')}",
            "symbol": s["symbol"], "sector": s["sector"],
            "logged_date": today_str, "due_date": due, "logged_cmp": s["cmp"],
            "sync_label": dz["sync_label"], "has_1red": dz["has_1red"],
            "entry_low": tp["entry_low"], "entry_high": tp["entry_high"],
            "stop_loss": tp["stop_loss"], "target_1": tp["target_1"], "target_2": tp["target_2"],
            "status": "WATCHING",
            "outcome_note": f"Awaiting Daily bullish close inside ${tp['entry_low']}–${tp['entry_high']}",
        })
        open_syms.add(s["symbol"])

    US_LEDGER_FILE.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + ("\n" if records else ""), encoding="utf-8")
    graded = [r for r in records if r.get("status") in ("TARGET_2", "T1_TRAIL", "STOP_LOSS")]
    wins = [r for r in graded if r.get("r_mult", 0) > 0]
    stats = {
        "total": len(records),
        "watching": sum(1 for r in records if r.get("status") == "WATCHING"),
        "active": sum(1 for r in records if r.get("status") == "ACTIVE"),
        "graded": len(graded),
        "hit_rate_pct": round(len(wins) / len(graded) * 100.0, 1) if graded else None,
    }
    return list(reversed(records)), stats


def main() -> None:
    t0 = time.time()
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_ist = now_utc.astimezone(IST)
    now_et = now_utc.astimezone(US_ET)

    stocks: list[dict[str, Any]] = []
    all_bt_trades: list[dict[str, Any]] = []
    errors: list[str] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(analyze_us_stock, item) for item in US_UNIVERSE]
        for fut in concurrent.futures.as_completed(futs):
            rec, bts, err = fut.result()
            if err:
                errors.append(err)
            if rec:
                stocks.append(rec)
                all_bt_trades.extend(bts)

    tier_rank = {"ACTIONABLE_NOW": 0, "APPROACHING": 1, "CONFLUENCE_RADAR": 2, "IN_SUPPLY_WAIT": 3, "NO_LOCATION": 4}
    stocks.sort(key=lambda s: (tier_rank.get(s["tier"], 9), -s["score"], s["symbol"]))

    n_tot = max(1, len(stocks))
    summary = {
        "total_scanned": len(stocks),
        "actionable_now": sum(1 for s in stocks if s["tier"] == "ACTIONABLE_NOW"),
        "approaching": sum(1 for s in stocks if s["tier"] == "APPROACHING"),
        "confluence_radar": sum(1 for s in stocks if s["tier"] == "CONFLUENCE_RADAR"),
        "in_supply_wait": sum(1 for s in stocks if s["tier"] == "IN_SUPPLY_WAIT"),
        "one_red_setups": sum(1 for s in stocks if s["best_dz"] and s["best_dz"]["has_1red"]),
        "breadth_d200_pct": round(sum(1 for s in stocks if s["emas"]["d200"] and s["cmp"] >= s["emas"]["d200"]) / n_tot * 100.0, 1),
        "breadth_w20_pct": round(sum(1 for s in stocks if s["emas"]["w20"] and s["cmp"] >= s["emas"]["w20"]) / n_tot * 100.0, 1),
        "breadth_m20_pct": round(sum(1 for s in stocks if s["emas"]["m20"] and s["cmp"] >= s["emas"]["m20"]) / n_tot * 100.0, 1),
    }

    sector_by_sym = {s["symbol"]: s["sector"] for s in stocks}
    daily_map = {
        s["symbol"]: [{"d": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4]} for b in s["charts"]["D"]]
        for s in stocks
    }
    fwd_rows, fwd_stats = update_us_forward_ledger(stocks, daily_map)
    bt_summary = ds.summarize_backtest(all_bt_trades, sector_by_sym)
    bt_summary["methodology"] = (
        "Strict zero-lookahead 4-year walk-forward across 30 US Swing Leaders: Fresh Weekly/Monthly Demand Zone tap "
        "+ Daily bullish confirmation close, 1% stop below zone Distal, 50% booked at 2R (trail rest to BE), "
        "50% at 3R or 45-session time stop, 0.25% slippage/spread buffer deducted."
    )

    payload = {
        "schema_version": "us-demand-supply-v1",
        "market": "US (NASDAQ / NYSE)",
        "currency": "USD",
        "updated_at_ist": now_ist.strftime("%Y-%m-%d %H:%M IST"),
        "updated_at_et": now_et.strftime("%Y-%m-%d %H:%M ET"),
        "updated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": round(time.time() - t0, 1),
        "sanitized_market_only": True,
        "fetch_errors": errors,
        "summary": summary,
        "strategy_blueprint": {
            "name": "US Equities Top-Down Demand & Supply Swing Strategy (Ankur Agarwal Method)",
            "principles": [
                "Top-Down Location First: Map Yearly -> Half-Yearly -> Quarterly -> Monthly -> Weekly Demand/Supply before looking at Daily entries.",
                "Multi-TF Nesting (Y+H+Q / H+Q+M): Highest-probability US swings form where a fresh Weekly/Daily buy base nests inside an untouched Monthly or Quarterly floor.",
                "Tested = Garbage Rule: Ignore already-tested supply ledges on the way up; target the Proximal edge of the first FRESH Weekly/Monthly supply wall (or trail into ATH blue sky).",
                "1-Red Candle in Rally: Lone red pause weeks inside strong AI/Semi or Big Tech uptrends (e.g. NVDA, MU, GOOGL, AAPL) often act as high-conviction institutional reload zones.",
                "Earnings & Volatility Risk Cap: Check upcoming US quarterly earnings dates before holding overnight; cap concurrent exposure to max 5 US swings (max 2 per sector, 1% risk/trade).",
            ],
        },
        "sectors": ds.build_sector_sync(stocks),
        "backtest": bt_summary,
        "forward_stats": fwd_stats,
        "forward_ledger": fwd_rows[:25],
        "stocks": stocks,
    }

    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"US Demand & Supply scan complete in {payload['elapsed_sec']}s | "
        f"Scanned: {len(stocks)} US Leaders | Errors: {len(errors)} | "
        f"Actionable: {summary['actionable_now']} | Approaching: {summary['approaching']} | "
        f"Size: {OUT_FILE.stat().st_size / 1024:.1f} KB"
    )
    if errors:
        print("ERRORS:", errors)
    print("US 4Y BACKTEST Overall:", bt_summary["overall"])
    print("US 4Y BACKTEST Capped(5/2):", bt_summary["portfolio_capped"]["max5_sec2"])
    print("US 4Y BACKTEST 1-Red(5/2):", bt_summary["portfolio_capped"]["one_red_max5_sec2"])


if __name__ == "__main__":
    main()
