"""Deep audit of the 2h breakout + trailing family, with hold-length control."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
PAIRS = F.available_pairs()
D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}

BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_frac": 0.5,
        "be_at": 0.0, "vol_mult": 0.0, "fng": "none", "risk_frac": 0.01,
        "fee": 0.0006, "max_leverage": 3.0, "bk_look": 10, "trail_atr": 2.0}

CASES = [
    ("2h L10 part0 to84 (7d)", {"partial_at": 0.0, "timeout_bars": 84}),
    ("2h L10 part1R to84", {"partial_at": 0.02, "timeout_bars": 84}),
    ("2h L10 part0 to48 (4d)", {"partial_at": 0.0, "timeout_bars": 48}),
    ("2h L10 part0 to36 (3d)", {"partial_at": 0.0, "timeout_bars": 36}),
    ("2h L10 part0 to24 (2d)", {"partial_at": 0.0, "timeout_bars": 24}),
    ("2h L10 part1R to48", {"partial_at": 0.02, "timeout_bars": 48}),
    ("2h L10 part1R to36", {"partial_at": 0.02, "timeout_bars": 36}),
    ("2h L10 part1R to24", {"partial_at": 0.02, "timeout_bars": 24}),
]


def ts(y):
    return int(datetime(y, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)


def run(name, extra):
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
    alltr = [t for _, tr in trs.values() for t in tr]
    a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
    b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
    pos = sum(1 for _, tr in trs.values()
              if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    pf = B.portfolio(trs, cfg, START, end, 3, 0.20, 1000.0)
    winR = [t["R"] for _, tr in trs.values() for t in tr
            if t["ts"] >= START]
    winR.sort(reverse=True)
    conc = (sum(winR[:8]) / sum(winR) * 100) if winR and sum(winR) else 0
    yrs = []
    for y in range(2021, 2027):
        yy = [t for t in alltr if ts(y) <= t["ts"] < ts(y + 1)]
        if yy:
            yrs.append(f"{y}:{sum(t['R'] for t in yy)/len(yy):+.2f}")
    print(f"\n=== {name}")
    print(f"  train {A['avg_R']:+.3f} | test {T['avg_R']:+.3f} PF {T.get('pf',0):.2f} "
          f"| window {W['avg_R']:+.3f} | pos {pos}/8")
    print(f"  MayDec ${pf['final']:.0f} {pf['ret_pct']:+.1f}% dd={pf['maxdd_pct']:.1f}% "
          f"n={pf['n']} skip={pf['skipped']} hold={T['avg_bars']*2/24:.1f}d "
          f"| top8={conc:.0f}% of R")
    print(f"  by year avgR: {' '.join(yrs)}")
    return pf


best = None
for name, extra in CASES:
    pf = run(name, extra)
    if best is None or pf["ret_pct"] > best[1]:
        best = (name, pf["ret_pct"])
print(f"\nBEST: {best[0]} {best[1]:+.1f}%")
