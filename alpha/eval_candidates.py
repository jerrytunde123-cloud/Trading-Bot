"""Evaluate candidate intraday configs across all complete pairs."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
print("pairs:", PAIRS)

CANDS = [
    ("2h sr both r3", 120, "sr", {"bias": "both", "rr": 3.0, "atr_mult": 2.0,
                                  "partial_at": 0.5, "timeout_bars": 0}),
    ("2h sr htf r3 t24", 120, "sr", {"bias": "htf", "rr": 3.0, "atr_mult": 2.0,
                                     "partial_at": 0.5, "timeout_bars": 24}),
    ("2h sr both r3 t24", 120, "sr", {"bias": "both", "rr": 3.0, "atr_mult": 2.0,
                                      "partial_at": 0.5, "timeout_bars": 24}),
    ("1h sweep htf r3 t24", 60, "sweep", {"bias": "htf", "rr": 3.0, "atr_mult": 2.0,
                                          "partial_at": 0.5, "timeout_bars": 24}),
    ("1h sweep htf r3 t36", 60, "sweep", {"bias": "htf", "rr": 3.0, "atr_mult": 2.0,
                                          "partial_at": 0.5, "timeout_bars": 36}),
    ("2h sweep ltf r2.5", 120, "sweep", {"bias": "ltf", "rr": 2.5, "atr_mult": 2.0,
                                         "partial_at": 0.5, "timeout_bars": 0}),
    ("2h sr+sweep both r3", 120, "sr_ob", {"bias": "both", "rr": 3.0, "atr_mult": 2.0,
                                           "partial_at": 0.5, "timeout_bars": 0}),
    ("1h sr htf r3 t24", 60, "sr", {"bias": "htf", "rr": 3.0, "atr_mult": 2.0,
                                    "partial_at": 0.5, "timeout_bars": 24}),
]

BASE = {"htf": 240, "vol_mult": 0.0, "fng": "none", "risk_frac": 0.01,
        "fee": 0.0006, "sr_pivot": 3, "sr_tol": 0.4, "sr_reject": False,
        "sw_look": 20, "sw_vol": 1.3, "sw_require_vol": True}

for name, tf, fam, extra in CANDS:
    p = dict(BASE)
    p.update(extra)
    cfg = B.make_cfg(p)
    trs = {}
    for sym in PAIRS:
        try:
            d, f, tr = B.run_pair(sym, tf, fam, p)
        except Exception as e:
            print(f"  {sym}: {e}")
            continue
        trs[sym] = (d, tr)
    alltr = [t for _, tr in trs.values() for t in tr]
    a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
    b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
    pos_te = sum(1 for _, tr in trs.values()
                 if tr and sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS)
                 / max(1, sum(1 for t in tr if t["ts"] >= B.SPLIT_TS)) > 0)
    pos_w = sum(1 for _, tr in trs.values()
                if sum(t["R"] for t in tr if t["ts"] >= B.WINDOW_START)
                / max(1, sum(1 for t in tr if t["ts"] >= B.WINDOW_START)) > 0)
    hold_h = (T["avg_bars"] * tf / 60) if T.get("n") else 0
    print(f"\n{name} | {tf}m {fam}")
    print(f"  train n={A['n']:>4} R={A['avg_R']:+.3f} PF={A['pf']:.2f} | "
          f"test n={T['n']:>4} R={T['avg_R']:+.3f} PF={T['pf']:.2f} | "
          f"window n={W['n']:>4} R={W['avg_R']:+.3f} | "
          f"pos test {pos_te}/{len(trs)} window {pos_w}/{len(trs)} | "
          f"hold~{hold_h:.0f}h")
    if T.get("n"):
        print("  per-pair test R:", " ".join(
            f"{s.replace('USDT','')}:{sum(t['R'] for t in tr if t['ts']>=B.SPLIT_TS)/max(1,sum(1 for t in tr if t['ts']>=B.SPLIT_TS)):+.2f}"
            for s, (_, tr) in trs.items()))
