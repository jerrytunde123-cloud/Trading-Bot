"""Finalist evaluation: per-pair, per-year, and portfolio robustness.

Each candidate is judged on: train / test / 2025-07+ expectancy, how many
pairs are positive out of sample, and whether the edge is spread across years
rather than coming from one lucky regime.
"""
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F


def ts(year, month=1, day=1):
    from datetime import datetime, timezone
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp() * 1000)


BASE = {"htf": 240, "vol_mult": 0.0, "fng": "none", "risk_frac": 0.01,
        "fee": 0.0006, "atr_mult": 2.0, "partial_at": 0.5, "partial_frac": 0.5}

CANDS = [
    ("A 1h ob cross20/50 r3 t24", 60, "ob",
     {"htf_mode": "cross", "htf_fast": 20, "htf_slow": 50, "bias": "htf",
      "rr": 3.0, "timeout_bars": 24}),
    ("B 1h ob cross12/26 r2.5 t24", 60, "ob",
     {"htf_mode": "cross", "htf_fast": 12, "htf_slow": 26, "bias": "htf",
      "rr": 2.5, "timeout_bars": 24}),
    ("C 2h pb cross20/50 r2.5 t24", 120, "pullback",
     {"htf_mode": "cross", "htf_fast": 20, "htf_slow": 50, "bias": "htf",
      "rr": 2.5, "timeout_bars": 24}),
    ("D 2h sr both r3", 120, "sr",
     {"htf_mode": "trend", "htf_fast": 50, "htf_slow": 100, "bias": "both",
      "rr": 3.0, "timeout_bars": 0}),
    ("E 1h pb cross12/26 r2.5 t24", 60, "pullback",
     {"htf_mode": "cross", "htf_fast": 12, "htf_slow": 26, "bias": "both",
      "rr": 2.5, "timeout_bars": 24}),
    ("F 2h sweep trend20/50 r3 t24", 120, "sweep",
     {"htf_mode": "trend", "htf_fast": 20, "htf_slow": 50, "bias": "both",
      "rr": 3.0, "timeout_bars": 24}),
    ("G 1h ob cross20/50 r2.5 t24", 60, "ob",
     {"htf_mode": "cross", "htf_fast": 20, "htf_slow": 50, "bias": "htf",
      "rr": 2.5, "timeout_bars": 24}),
]

PAIRS = F.available_pairs()
print("pairs:", PAIRS)

YEARS = [2020, 2021, 2022, 2023, 2024, 2025, 2026]

for name, tf, fam, extra in CANDS:
    p = dict(BASE)
    p.update(extra)
    cfg = B.make_cfg(p)
    trs = {}
    for sym in PAIRS:
        d, f, tr = B.run_pair(sym, tf, fam, p)
        trs[sym] = (d, tr)
    alltr = [t for _, tr in trs.values() for t in tr]
    a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
    b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))

    pos_te = sum(1 for _, tr in trs.values()
                 if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
    pos_w = sum(1 for _, tr in trs.values()
                if sum(t["R"] for t in tr if t["ts"] >= B.WINDOW_START) > 0)
    hold = T["avg_bars"] * tf / 60 if T["n"] else 0
    print(f"\n=== {name}  ({tf}m {fam})")
    print(f"  train n={A['n']:>4} R={A['avg_R']:+.3f} PF={A['pf']:.2f} | "
          f"test n={T['n']:>4} R={T['avg_R']:+.3f} PF={T['pf']:.2f} | "
          f"window n={W['n']:>4} R={W['avg_R']:+.3f} PF={W['pf']:.2f}")
    print(f"  positive pairs: test {pos_te}/{len(trs)}  window {pos_w}/{len(trs)}"
          f" | hold ~{hold:.0f}h")
    # per pair test
    parts = []
    for s, (_, tr) in trs.items():
        te = [t for t in tr if t["ts"] >= B.SPLIT_TS]
        if te:
            parts.append(f"{s.replace('USDT','')}:{len(te)}/{sum(t['R'] for t in te):+.1f}")
    print("  test n/sumR:", " ".join(parts))
    # per year pooled
    yline = []
    for y in YEARS:
        lo, hi = ts(y), ts(y + 1)
        yy = [t for t in alltr if lo <= t["ts"] < hi]
        if yy:
            yline.append(f"{y}:{len(yy)}/{sum(t['R'] for t in yy)/len(yy):+.3f}")
    print("  by year n/avgR:", " ".join(yline))
    # portfolio window with brake
    wins = {s: (d, [t for t in tr if t["ts"] >= B.WINDOW_START])
            for s, (d, tr) in trs.items()}
    pf = B.portfolio(wins, cfg, B.WINDOW_START, int(1.8e12), 3, 0.20)
    pf2 = B.portfolio(trs, cfg, B.SPLIT_TS, int(1.8e12), 3, 0.20)
    print(f"  portfolio 2025-07+ ret={pf['ret_pct']:+.1f}% dd={pf['maxdd_pct']:.1f}% "
          f"n={pf['n']} | 2025+ ret={pf2['ret_pct']:+.1f}% dd={pf2['maxdd_pct']:.1f}% n={pf2['n']}")
