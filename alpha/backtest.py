"""Backtest helpers for the alpha bot.

Reuses the validated execution engine (`bot_work/engine.py`) for intrabar
stop/target handling, fees and partial/break-even logic, and adds:
  - train / out-of-sample split
  - pooled multi-pair statistics
  - a portfolio simulator with a position cap and optional drawdown brake
"""
import os
import sys
from datetime import datetime, timezone

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HOME, "bot_work"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import engine as E
import features as F

SPLIT_TS = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
WINDOW_START = int(datetime(2025, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)


def ts_of(datestr):
    y, m, dd = map(int, datestr.split("-"))
    return int(datetime(y, m, dd, tzinfo=timezone.utc).timestamp() * 1000)


def make_cfg(p):
    return E.Cfg(
        sl_mode="atr",
        atr_mult=p.get("atr_mult", 2.0),
        rr=p.get("rr", 2.5),
        partial_at=p.get("partial_at", 0.5),
        partial_frac=p.get("partial_frac", 0.5),
        trail_atr=p.get("trail_atr", 0.0),
        be_at=p.get("be_at", 0.0),
        be_buffer=p.get("be_buffer", 0.0012),
        timeout_bars=p.get("timeout_bars", 0),
        early_exit_bars=p.get("early_exit_bars", 0),
        early_exit_if_mfe_below=p.get("early_exit_if_mfe_below", -1.0),
        fee=p.get("fee", 0.0006),
        risk_frac=p.get("risk_frac", 0.01),
        max_leverage=p.get("max_leverage", 3.0),
    )


def run_pair(symbol, tf, strat, p, htf=None):
    d = F.load_pair(symbol, tf)
    f = F.add_features(d, htf_min=htf or p.get("htf", 240),
                       fast=p.get("fast", 20), slow=p.get("slow", 50),
                       trend=p.get("trend", 200),
                       htf_mode=p.get("htf_mode", "trend"),
                       htf_fast=p.get("htf_fast", 50),
                       htf_slow=p.get("htf_slow", 100))
    sig = F.strategy_signals(strat, d, f, p)
    d2 = dict(d)
    d2["_atr"] = f.atr
    d2["_atr2"] = f.atr
    tr = E.simulate(d2, sig, make_cfg(p))
    return d, f, tr


def split_index(d, split_ts=SPLIT_TS):
    return next((i for i, t in enumerate(d["ts"]) if t >= split_ts), len(d["ts"]))


def years_between(a, b):
    return (b - a) / (365.25 * 86400 * 1000)


def period_metrics(tr, cfg, lo_ts, hi_ts):
    sub = [t for t in tr if lo_ts <= t["ts"] < hi_ts]
    return E.metrics(sub, cfg, years_between(lo_ts, hi_ts))


def pooled(trades_list):
    ts = [t for tr in trades_list for t in tr]
    if not ts:
        return {"n": 0, "wr": 0.0, "avgR": 0.0, "pf": 0.0}
    w = [t for t in ts if t["net"] > 0]
    gp = sum(t["net"] for t in w)
    gl = -sum(t["net"] for t in ts if t["net"] <= 0)
    return {"n": len(ts), "wr": 100 * len(w) / len(ts),
            "avgR": sum(t["R"] for t in ts) / len(ts),
            "pf": (gp / gl) if gl > 0 else 99.0}


def portfolio(trades_by_pair, cfg, t0_ts, t1_ts, max_positions=3,
              pause_dd=None, start=1000.0):
    """Chronological portfolio with a position cap.

    trades_by_pair: {symbol: (d, trades)}. Only trades entering/exiting inside
    [t0_ts, t1_ts) are considered. Returns a summary dict.
    """
    events = []
    for sym, (d, tr) in trades_by_pair.items():
        for idx, t in enumerate(tr):
            entry_ts = t["ts"]
            exit_ts = d["ts"][t["i_exit"]]
            if entry_ts < t0_ts or exit_ts >= t1_ts:
                continue
            # Entries (1) come before exits (2) for a trade that enters and
            # exits on the same bar; normal exits (0) still run first at a
            # timestamp so the slot is free for a new entry.
            same_bar = entry_ts == exit_ts
            events.append((entry_ts, 1, sym, idx, t, exit_ts, True))
            events.append((exit_ts, 2 if same_bar else 0, sym, idx, t,
                           exit_ts, False))
    events.sort(key=lambda x: (x[0], x[1]))

    eq = start
    peak = eq
    mdd = 0.0
    open_pos = {}
    realized = []
    skipped = 0
    for when, kind, sym, idx, t, exit_ts, is_entry in events:
        if not is_entry:
            if sym not in open_pos:
                continue
            pos_idx, notional = open_pos.pop(sym)
            if pos_idx != idx:
                continue
            pnl = notional * t["net"]
            eq += pnl
            peak = max(peak, eq)
            mdd = max(mdd, (peak - eq) / peak)
            realized.append((exit_ts, sym, t, pnl, eq))
        else:
            if pause_dd is not None and (peak - eq) / peak >= pause_dd:
                skipped += 1
                continue
            if sym in open_pos or len(open_pos) >= max_positions:
                skipped += 1
                continue
            notional = min(eq * cfg.risk_frac / t["sl_dist_pct"],
                           eq * cfg.max_leverage)
            open_pos[sym] = (idx, notional)
    n = len(realized)
    wins = sum(1 for x in realized if x[3] > 0)
    avg_r = sum(x[2]["R"] for x in realized) / n if n else 0.0
    return {"n": n, "skipped": skipped, "wins": wins,
            "wr": 100 * wins / n if n else 0.0,
            "avgR": avg_r, "final": eq,
            "ret_pct": (eq / start - 1) * 100, "maxdd_pct": mdd * 100,
            "realized": realized}


def fmt_pooled(m, label=""):
    return (f"{label:<28} n={m['n']:>5} wr={m['wr']:5.1f}% "
            f"avgR={m['avgR']:+.3f} PF={m['pf']:.2f}")
