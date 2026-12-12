"""2.5% risk: what does it actually do to return and drawdown?

Same deployed 2h breakout signals. Tests no latch / latch / 2 vs 3 positions,
plus a 1R-partial variant for comparison.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
PAIRS = F.available_pairs()
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_at": 0.0,
        "partial_frac": 0.5, "trail_atr": 0.0, "be_at": 0.0,
        "timeout_bars": 84, "fee": 0.0006, "bk_look": 10, "bk_buf": 0.0,
        "vol_mult": 0.0, "fng": "none", "max_leverage": 3.0}

D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}


def build(partial=0.0):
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


def run(trs, risk, maxpos, brake):
    cfg = B.make_cfg(dict(BASE, risk_frac=risk))
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    m = B.portfolio(trs, cfg, START, end, maxpos, brake, 1000.0)
    rets, dds, hits, ruin = [], [], 0, 0
    for t0 in starts():
        q = B.portfolio(trs, cfg, t0, add_months(t0, 6), maxpos, brake, 1000.0)
        if q["n"] == 0:
            continue
        rets.append(q["ret_pct"])
        dds.append(q["maxdd_pct"])
        if q["final"] >= 1500:
            hits += 1
        if q["final"] < 500:
            ruin += 1
    return m, rets, dds, hits, ruin


for label, partial in (("no partial", 0.0), ("partial 1R", 0.02)):
    trs = build(partial)
    print(f"\n=== {label}")
    print(f"{'risk':>5} {'pos':>3} {'brake':<6} | {'MayDec':>8} {'DD':>5} "
          f"{'$':>8} | {'med6':>7} {'mean':>7} {'min':>7} {'max':>7} | "
          f"{'mDD':>5} {'wDD':>5} | {'>=500':>7} {'<$500':>5}")
    for risk in (0.02, 0.025, 0.03):
        for maxpos in (2, 3):
            for brake_name, brake in (("none", None), ("20%", 0.20)):
                m, rets, dds, hits, ruin = run(trs, risk, maxpos, brake)
                print(f"{risk*100:>4.1f}% {maxpos:>3} {brake_name:<6} | "
                      f"{m['ret_pct']:>+7.1f}% {m['maxdd_pct']:>4.1f}% "
                      f"${m['final']:>7.0f} | {statistics.median(rets):>+6.1f}% "
                      f"{statistics.mean(rets):>+6.1f}% {min(rets):>+6.1f}% "
                      f"{max(rets):>+6.1f}% | {statistics.median(dds):>4.1f}% "
                      f"{max(dds):>4.1f}% | {hits:>3}/{len(rets):<3} "
                      f"{ruin:>3}/{len(rets):<3}")
