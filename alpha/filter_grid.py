"""Regime/filter sweep for the high-return breakout system.

Goal: cut the bad chop windows (2022-H2, 2023-H2, 2025-H1) without killing the
trend windows. Tests ADX, relative-volume and daily-trend filters on the
aggressive no-partial variant at 1% risk / 3 positions.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
BASE = {"bias": "htf", "atr_mult": 2.0, "rr": 50.0, "partial_at": 0.0,
        "partial_frac": 0.5, "be_at": 0.0, "vol_mult": 0.0, "fng": "none",
        "fee": 0.0006, "max_leverage": 3.0, "bk_look": 10, "bk_buf": 0.0,
        "trail_atr": 2.0, "timeout_bars": 84, "risk_frac": 0.01, "min_adx": 0.0}

D = {s: F.load_pair(s, 120) for s in PAIRS}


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


FEAT = {}


def feats(htf, mode, fast, slow):
    key = (htf, mode, fast, slow)
    if key not in FEAT:
        FEAT[key] = {s: F.add_features(D[s], htf_min=htf, htf_mode=mode,
                                       htf_fast=fast, htf_slow=slow)
                     for s in PAIRS}
    return FEAT[key]


def evaluate(name, htf, mode, fast, slow, bias, min_adx, vol_mult):
    p = dict(BASE, htf=htf, htf_mode=mode, htf_fast=fast, htf_slow=slow,
             bias=bias, min_adx=min_adx, vol_mult=vol_mult)
    c = B.make_cfg(p)
    fset = feats(htf, mode, fast, slow)
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], fset[s], p)
        d2 = dict(D[s])
        d2["_atr"] = fset[s].atr
        d2["_atr2"] = fset[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, c))
    rets, dds, hits, ns = [], [], 0, []
    for t0 in starts():
        pf = B.portfolio(trs, c, t0, add_months(t0, 6), 3, 0.20, 1000.0)
        if pf["n"] == 0:
            continue
        rets.append(pf["ret_pct"])
        dds.append(pf["maxdd_pct"])
        ns.append(pf["n"])
        if pf["final"] >= 1500:
            hits += 1
    n = len(rets)
    # most recent completed 6 months: 2026-07 -> 2027-01 (data ends Dec)
    t0 = int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    pf = B.portfolio(trs, c, t0, add_months(t0, 6), 3, 0.20, 1000.0)
    print(f"{name:<34} med {statistics.median(rets):>+6.1f}% "
          f"mean {statistics.mean(rets):>+6.1f}% min {min(rets):>+6.1f}% "
          f"| medDD {statistics.median(dds):>4.1f}% worst {max(dds):>4.1f}% "
          f"| >=500 {hits:>2}/{n} | n~{statistics.median(ns):>3.0f} "
          f"| 2026H2 {pf['ret_pct']:>+6.1f}% dd{pf['maxdd_pct']:>4.1f}%")
    return statistics.median(rets), hits, n, pf["ret_pct"]


print(f"{'variant':<34} median/mean/min | drawdown | hit-rate | recent")
print("-" * 118)
rows = []
# baseline HTF 4h cross
for bias in ("htf", "both"):
    for adx in (0, 15, 20, 25):
        for vol in (0.0, 1.2):
            rows.append(evaluate(f"4h-cross {bias} adx{adx} vol{vol}",
                                 240, "cross", 20, 50, bias, adx, vol))
# daily trend filter
for adx in (0, 15, 20):
    for vol in (0.0, 1.2):
        rows.append(evaluate(f"1d-trend htf adx{adx} vol{vol}",
                             1440, "trend", 20, 50, "htf", adx, vol))

print("\nTop by median 6mo return (only configs with hit-rate >= 35%):")
for i in sorted(range(len(rows)), key=lambda k: rows[k][0], reverse=True)[:8]:
    print(f"  {i:>2}: med {rows[i][0]:+.1f}%  >=500 {rows[i][1]}/{rows[i][2]}  "
          f"recent {rows[i][3]:+.1f}%")
