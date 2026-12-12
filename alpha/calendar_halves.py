"""Calendar half-year backtest: Jan-Jun and Jul-Dec for 2021-2026.

Puts every candidate profile on the SAME disjoint windows so we are not
cherry-picking one six-month stretch. Each window starts fresh at $1,000.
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
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_at": 0.0,
        "partial_frac": 0.5, "trail_atr": 0.0, "be_at": 0.0,
        "timeout_bars": 84, "fee": 0.0006, "bk_look": 10, "bk_buf": 0.0,
        "vol_mult": 0.0, "fng": "none", "max_leverage": 3.0}

# label -> (risk_frac, maxpos, rr)
PROFILES = {
    "1.5% 3pos 50R": (0.015, 3, 50.0),
    "1.5% 3pos 10R": (0.015, 3, 10.0),
    "2.5% 2pos 50R": (0.025, 2, 50.0),
    "2.5% 3pos 50R": (0.025, 3, 50.0),
    "2.5% 3pos 10R": (0.025, 3, 10.0),
    "3.0% 3pos 50R": (0.030, 3, 50.0),
}

D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}


def ts(y, m):
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


# disjoint calendar half-years 2021H1 .. 2026H2
WINDOWS = []  # (label, start_ts, end_ts)
for y in range(2021, 2027):
    WINDOWS.append((f"{y} H1", ts(y, 1), ts(y, 7)))
    WINDOWS.append((f"{y} H2", ts(y, 7), ts(y + 1, 1)))
# trim final window to last data bar
LAST = max(d["ts"][-1] for d in D.values()) + 2 * 3_600_000
WINDOWS[-1] = (WINDOWS[-1][0], WINDOWS[-1][1], LAST)


def build_trades(rr):
    p = dict(BASE, rr=rr)
    c = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], Fd[s], p)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, c))
    return trs


TRADES = {rr: build_trades(rr) for rr in sorted({v[2] for v in PROFILES.values()})}

# results[label][window] = (ret, dd, n, final)
results = {lab: {} for lab in PROFILES}
for lab, (risk, maxpos, rr) in PROFILES.items():
    c = B.make_cfg(dict(BASE, rr=rr, risk_frac=risk))
    trs = TRADES[rr]
    for wname, t0, t1 in WINDOWS:
        q = B.portfolio(trs, c, t0, t1, maxpos, None, 1000.0)
        results[lab][wname] = (q["ret_pct"], q["maxdd_pct"], q["n"], q["final"])


def show():
    hdr = f"{'window':<8}"
    for lab in PROFILES:
        hdr += f" | {lab:>14}"
    print(hdr)
    print(f"{'':8}" + (" | " + f"{'ret / DD / n':>14}") * len(PROFILES))
    print("-" * len(hdr))
    for wname, _, _ in WINDOWS:
        line = f"{wname:<8}"
        for lab in PROFILES:
            r, dd, n, fin = results[lab][wname]
            line += f" | {r:>+6.1f}% {dd:>4.1f}% {n:>2}"
        print(line)
    print("-" * len(hdr))
    for lab in PROFILES:
        rets = [results[lab][w][0] for w, _, _ in WINDOWS]
        dds = [results[lab][w][1] for w, _, _ in WINDOWS]
        neg = sum(1 for r in rets if r < 0)
        win = sum(1 for r in rets if r >= 50)   # doubled = +$500
        print(f"{lab:<16} med {statistics.median(rets):>+7.1f}%  mean {statistics.mean(rets):>+7.1f}%  "
              f"min {min(rets):>+7.1f}%  max {max(rets):>+7.1f}%  | "
              f"medDD {statistics.median(dds):>5.1f}%  worstDD {max(dds):>5.1f}%  | "
              f"neg {neg}/{len(rets)}  +50% {win}/{len(rets)}")


print("Rule: each window = fresh $1,000, no latch, 3% daily pause, disjoint calendar halves.\n")
show()
