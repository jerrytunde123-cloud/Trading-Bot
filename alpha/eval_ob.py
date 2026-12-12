"""Validate order-block candidates across all complete pairs + portfolio."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
print("pairs:", PAIRS)

CONFIGS = [
    ("1h OB c20/50 r2 t24", 60, {"htf_mode": "cross", "htf_fast": 20,
                                 "htf_slow": 50, "bias": "htf", "rr": 2.0,
                                 "timeout_bars": 24}),
    ("1h OB c20/50 r2.5 t24", 60, {"htf_mode": "cross", "htf_fast": 20,
                                   "htf_slow": 50, "bias": "htf", "rr": 2.5,
                                   "timeout_bars": 24}),
    ("1h OB c20/50 r3 t24", 60, {"htf_mode": "cross", "htf_fast": 20,
                                 "htf_slow": 50, "bias": "htf", "rr": 3.0,
                                 "timeout_bars": 24}),
    ("1h OB c12/26 r2.5 t24", 60, {"htf_mode": "cross", "htf_fast": 12,
                                   "htf_slow": 26, "bias": "htf", "rr": 2.5,
                                   "timeout_bars": 24}),
    ("1h OB c12/26 r3 t36", 60, {"htf_mode": "cross", "htf_fast": 12,
                                 "htf_slow": 26, "bias": "htf", "rr": 3.0,
                                 "timeout_bars": 36}),
    ("1h OB c20/50 r2 t36", 60, {"htf_mode": "cross", "htf_fast": 20,
                                 "htf_slow": 50, "bias": "htf", "rr": 2.0,
                                 "timeout_bars": 36}),
]
BASE = {"htf": 240, "atr_mult": 2.0, "partial_at": 0.5, "vol_mult": 0.0,
        "fng": "none", "risk_frac": 0.01, "fee": 0.0006,
        "ob_disp": 1.0, "ob_look": 4, "ob_max_age": 50, "ob_reject": True}

for name, tf, extra in CONFIGS:
    p = dict(BASE)
    p.update(extra)
    cfg = B.make_cfg(p)
    trs = {}
    for sym in PAIRS:
        d, f, tr = B.run_pair(sym, tf, "ob", p)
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
    print(f"\n{name}")
    print(f"  train n={A['n']:>4} R={A['avg_R']:+.3f} PF={A['pf']:.2f} | "
          f"test n={T['n']:>4} R={T['avg_R']:+.3f} PF={T['pf']:.2f} | "
          f"window n={W['n']:>4} R={W['avg_R']:+.3f} | "
          f"pos test {pos_te}/{len(trs)} window {pos_w}/{len(trs)} | "
          f"hold~{T['avg_bars']*tf/60:.0f}h")
    parts = []
    for s, (_, tr) in trs.items():
        te = [t for t in tr if t["ts"] >= B.SPLIT_TS]
        parts.append(f"{s.replace('USDT','')}:{len(te)}/{sum(t['R'] for t in te):+.1f}")
    print("  test per pair (n/sumR):", " ".join(parts))
