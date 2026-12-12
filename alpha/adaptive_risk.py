"""Risk-policy research: hard latch vs taper vs cooldown vs no brake.

The current live bot latches forever at 20% drawdown, which is why raising
per-trade risk above ~1% makes 6-month returns collapse. This tests alternatives
on the same trade stream and rolls them across all 6-month windows.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_frac": 0.5,
        "be_at": 0.0, "vol_mult": 0.0, "fng": "none", "fee": 0.0006,
        "max_leverage": 3.0, "bk_look": 10, "bk_buf": 0.0, "trail_atr": 0.0,
        "timeout_bars": 84}

D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}


def starts():
    out = []
    for y in range(2021, 2027):
        for m in range(1, 13):
            if (y, m) > (2026, 7):
                return out
            out.append(int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000))


def add_months(ts, n):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    y, m = d.year, d.month + n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


def build(partial):
    p = dict(BASE, partial_at=partial)
    c = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], Fd[s], p)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, c))
    return trs


def sim(trs, t0, t1, risk, policy, maxpos=3):
    events = []
    for sym, (d, tr) in trs.items():
        for t in tr:
            a, b = t["ts"], d["ts"][t["i_exit"]]
            if a < t0 or b >= t1:
                continue
            events.append((a, 1, sym, t, b))
            events.append((b, 0, sym, t, b))
    events.sort(key=lambda x: (x[0], x[1]))
    eq = 1000.0
    peak = eq
    mdd = 0.0
    open_pos = {}
    realized = 0
    paused_until = 0
    for when, kind, sym, t, b in events:
        if kind == 0:
            if sym not in open_pos:
                continue
            notional = open_pos.pop(sym)
            eq += notional * t["net"]
            peak = max(peak, eq)
            mdd = max(mdd, (peak - eq) / peak)
            realized += 1
            continue
        dd = (peak - eq) / peak
        if policy == "latch" and dd >= 0.20:
            continue
        if policy == "cooldown":
            if dd >= 0.20:
                paused_until = max(paused_until, when + 30 * 86_400_000)
            if when < paused_until:
                continue
        r = risk
        if policy == "taper":
            if dd >= 0.25:
                r *= 0.1
            elif dd >= 0.20:
                r *= 0.25
            elif dd >= 0.15:
                r *= 0.5
        if sym in open_pos or len(open_pos) >= maxpos:
            continue
        notional = min(eq * r / t["sl_dist_pct"], eq * 3.0)
        open_pos[sym] = notional
    return {"ret": (eq / 1000 - 1) * 100, "dd": mdd * 100, "n": realized}


def run(trs, risk, policy):
    rets, dds, hits, ns = [], [], 0, []
    for t0 in starts():
        r = sim(trs, t0, add_months(t0, 6), risk, policy)
        if r["n"] == 0:
            continue
        rets.append(r["ret"])
        dds.append(r["dd"])
        ns.append(r["n"])
        if r["ret"] >= 50:
            hits += 1
    t0 = int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    rec = sim(trs, t0, add_months(t0, 6), risk, policy)
    return (statistics.median(rets), statistics.mean(rets), min(rets),
            max(rets), statistics.median(dds), max(dds), hits, len(rets),
            statistics.median(ns), rec)


for name, part in (("A no-partial", 0.0), ("B partial@1R", 0.02)):
    trs = build(part)
    print(f"\n=== {name}")
    print(f"{'risk':>5} {'policy':<9} | {'median':>7} {'mean':>7} {'min':>7} "
          f"{'max':>7} | {'medDD':>5} {'worst':>5} | {'>=500':>7} | "
          f"{'n~':>3} | recent")
    for risk in (0.01, 0.015, 0.02):
        for policy in ("latch", "taper", "cooldown", "none"):
            med, mean, lo, hi, mdd, wdd, hits, n, nmed, rec = run(
                trs, risk, policy)
            print(f"{risk*100:>4.1f}% {policy:<9} | {med:>+6.1f}% {mean:>+6.1f}% "
                  f"{lo:>+6.1f}% {hi:>+6.1f}% | {mdd:>4.1f}% {wdd:>4.1f}% | "
                  f"{hits:>3}/{n:<3} | {nmed:>3.0f} | "
                  f"{rec['ret']:>+6.1f}% dd{rec['dd']:>4.1f}%")
