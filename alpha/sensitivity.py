"""Parameter sensitivity around the chosen 1h order-block config.

Reuses per-pair features so only signals + simulation are recomputed. A genuine
edge should be positive across neighbouring settings, not just one magic point.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 3.0, "partial_at": 0.5,
        "partial_frac": 0.5, "timeout_bars": 24, "vol_mult": 0.0,
        "fng": "none", "risk_frac": 0.01, "fee": 0.0006, "ob_disp": 1.0,
        "ob_look": 4, "ob_max_age": 50, "ob_reject": True}

VARIANTS = []
for rr in (2.5, 3.0, 3.5):
    VARIANTS.append((f"rr={rr}", {"rr": rr}))
for atr in (1.5, 2.5):
    VARIANTS.append((f"atr={atr}", {"atr_mult": atr}))
for d in (0.8, 1.2):
    VARIANTS.append((f"disp={d}", {"ob_disp": d}))
for to in (18, 36):
    VARIANTS.append((f"timeout={to}", {"timeout_bars": to}))
for age in (30, 80):
    VARIANTS.append((f"max_age={age}", {"ob_max_age": age}))

feat = {}
for sym in PAIRS:
    d = F.load_pair(sym, 60)
    f = F.add_features(d, htf_min=240, htf_mode="cross",
                       htf_fast=20, htf_slow=50)
    feat[sym] = (d, f)

print(f"{'variant':<14} | {'trN':>4} {'trR':>7} | {'teN':>4} {'teR':>7} "
      f"{'tePF':>5} | {'wN':>4} {'wR':>7} | {'posTe':>5} {'posW':>4}")
print("-" * 92)


def evaluate(p):
    cfg = B.make_cfg(p)
    trs = {}
    for sym in PAIRS:
        d, f = feat[sym]
        sig = F.strategy_signals("ob", d, f, p)
        d2 = dict(d)
        d2["_atr"] = f.atr
        d2["_atr2"] = f.atr
        trs[sym] = (d, B.E.simulate(d2, sig, cfg))
    alltr = [t for _, tr in trs.values() for t in tr]
    a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
    b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
    pos_te = sum(1 for _, tr in trs.values()
                 if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
    pos_w = sum(1 for _, tr in trs.values()
                if sum(t["R"] for t in tr if t["ts"] >= B.WINDOW_START) > 0)
    return A, T, W, pos_te, pos_w


# baseline
A, T, W, pt, pw = evaluate(dict(BASE))
print(f"{'baseline':<14} | {A['n']:>4} {A['avg_R']:+7.3f} | {T['n']:>4} "
      f"{T['avg_R']:+7.3f} {T['pf']:>5.2f} | {W['n']:>4} {W['avg_R']:+7.3f} "
      f"| {pt:>3}/{len(PAIRS):<2} {pw:>2}/{len(PAIRS):<2}")

for name, extra in VARIANTS:
    p = dict(BASE)
    p.update(extra)
    A, T, W, pt, pw = evaluate(p)
    print(f"{name:<14} | {A['n']:>4} {A['avg_R']:+7.3f} | {T['n']:>4} "
          f"{T['avg_R']:+7.3f} {T['pf']:>5.2f} | {W['n']:>4} {W['avg_R']:+7.3f} "
          f"| {pt:>3}/{len(PAIRS):<2} {pw:>2}/{len(PAIRS):<2}")
