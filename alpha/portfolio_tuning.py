"""Portfolio-construction tuning: can more concurrent positions lift the median
6-month return toward +50% without blowing the 20% drawdown budget?

Tests max_positions 3..8 for the two breakout exit variants at 1% and 1.5%
risk across all rolling 6-month windows since 2021.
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
        "max_leverage": 3.0, "bk_look": 10, "bk_buf": 0.0, "trail_atr": 2.0,
        "timeout_bars": 84, "risk_frac": 0.01}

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
    p = dict(BASE)
    p["partial_at"] = partial
    c = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], Fd[s], p)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, c))
    return trs


def run(trs, risk, maxpos, brake=0.20):
    cfg = B.make_cfg(dict(BASE, risk_frac=risk))
    rets, dds, hits, worst = [], [], 0, None
    t1 = add_months(starts()[0], 6)
    last = None
    for t0 in starts():
        pf = B.portfolio(trs, cfg, t0, add_months(t0, 6), maxpos, brake, 1000.0)
        if pf["n"] == 0:
            continue
        rets.append(pf["ret_pct"])
        dds.append(pf["maxdd_pct"])
        if pf["final"] >= 1500:
            hits += 1
        if worst is None or pf["ret_pct"] < worst[1]:
            worst = (t0, pf["ret_pct"], pf["maxdd_pct"])
    n = len(rets)
    return (statistics.median(rets), statistics.mean(rets), min(rets),
            max(rets), statistics.median(dds), max(dds), hits, n, worst)


for name, part in (("A no-partial", 0.0), ("B partial@1R", 0.02)):
    trs = build(part)
    for risk in (0.01, 0.015):
        print(f"\n=== {name} @ {risk*100:.1f}% risk")
        print(f"{'pos':>4} | {'median':>8} {'mean':>8} {'min':>8} {'max':>8} | "
              f"{'medDD':>6} {'worstDD':>7} | {'>=500':>7} | worst window")
        for mp in (3, 4, 5, 6, 8):
            med, mean, lo, hi, mdd, wdd, hits, n, worst = run(trs, risk, mp)
            ws = (datetime.fromtimestamp(worst[0] / 1000, timezone.utc)
                  .strftime("%Y-%m") + f" {worst[1]:+.0f}%/dd{worst[2]:.0f}")
            print(f"{mp:>4} | {med:>+7.1f}% {mean:>+7.1f}% {lo:>+7.1f}% "
                  f"{hi:>+7.1f}% | {mdd:>5.1f}% {wdd:>6.1f}% | "
                  f"{hits:>3}/{n:<3} | {ws}")
