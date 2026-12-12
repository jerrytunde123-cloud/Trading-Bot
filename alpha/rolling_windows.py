"""Rolling 6-month windows: how often does this really make +$500 on $1k?

The May-Dec 2026 result was used during selection, so it is optimistic. This
script runs every monthly-aligned 6-month window from 2021 to 2026 with the
same trade set and reports the distribution of returns and drawdowns.
"""
import os
import sys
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

CASES = {
    "A no-partial": {"partial_at": 0.0},
    "B partial@1R": {"partial_at": 0.02},
}

# Build each pair's trade list once per variant.
D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}


def month_starts():
    out = []
    y, m = 2021, 1
    while (y, m) <= (2026, 7):
        out.append(int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def add_months(ts, n):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    y, m = d.year, d.month + n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


def build_trades(extra):
    p = dict(BASE)
    p.update(extra)
    cfg = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], Fd[s], p)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, cfg))
    return trs


def summarize(name, trs, risk, brake=0.20):
    cfg = B.make_cfg(dict(BASE, risk_frac=risk))
    rets, dds, hits = [], [], 0
    rows = []
    for t0 in month_starts():
        t1 = add_months(t0, 6)
        pf = B.portfolio(trs, cfg, t0, t1, 3, brake, 1000.0)
        rets.append(pf["ret_pct"])
        dds.append(pf["maxdd_pct"])
        rows.append((t0, pf))
        if pf["final"] - 1000.0 >= 500.0:
            hits += 1
    n = len(rets)
    import statistics
    print(f"\n{name} @ {risk*100:.1f}% risk  ({n} overlapping 6mo windows)")
    print(f"  median {statistics.median(rets):+.1f}%  mean {statistics.mean(rets):+.1f}% "
          f"  min {min(rets):+.1f}%  max {max(rets):+.1f}%")
    print(f"  median DD {statistics.median(dds):.1f}%  worst DD {max(dds):.1f}%")
    print(f"  windows >= +$500: {hits}/{n} ({100*hits/n:.0f}%)")
    # list the worst and best
    rows.sort(key=lambda r: r[1]["ret_pct"])
    def lab(t):
        return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m")
    print("  worst:", " ".join(f"{lab(t)}={p['ret_pct']:+.0f}%/dd{p['maxdd_pct']:.0f}"
                               for t, p in rows[:3]))
    print("  best :", " ".join(f"{lab(t)}={p['ret_pct']:+.0f}%/dd{p['maxdd_pct']:.0f}"
                               for t, p in rows[-3:]))
    # calendar-year halves for a non-overlapping view
    print("  fixed Jan-Jun / Jul-Dec:")
    for y in range(2021, 2027):
        for h, (m0, m1) in enumerate(((1, 7), (7, 13))):
            a = int(datetime(y, m0, 1, tzinfo=timezone.utc).timestamp() * 1000)
            b = int(datetime(y + (m1 // 13), m1 % 13 or 1, 1,
                             tzinfo=timezone.utc).timestamp() * 1000)
            pf = B.portfolio(trs, cfg, a, b, 3, brake, 1000.0)
            if pf["n"] == 0:
                continue
            print(f"    {y}-{'H1' if h == 0 else 'H2'}: {pf['ret_pct']:+6.1f}% "
                  f"dd={pf['maxdd_pct']:>4.1f}% n={pf['n']}")


for name, extra in CASES.items():
    trs = build_trades(extra)
    for risk in (0.01, 0.015, 0.02):
        summarize(name, trs, risk)
