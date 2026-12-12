"""Robustness grid for the breakout + partial-at-1R + ATR-trail family.

If the May-Dec 2026 result only appears at one magic parameter set, it is
overfit. If it appears across neighbouring settings, the structure is credible
(though still regime-dependent).
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_frac": 0.5,
        "be_at": 0.0, "vol_mult": 0.0, "fng": "none", "risk_frac": 0.01,
        "fee": 0.0006, "max_leverage": 3.0, "timeout_bars": 168}

PAIRS = F.available_pairs()
TF_CACHE = {}


def data(sym, tf):
    key = (sym, tf)
    if key not in TF_CACHE:
        d = F.load_pair(sym, tf)
        f = F.add_features(d, htf_min=240, htf_mode="cross",
                           htf_fast=20, htf_slow=50)
        TF_CACHE[key] = (d, f)
    return TF_CACHE[key]


rows = []
for tf in (60, 120):
    for look in (10, 20, 40):
        for trail in (2.0, 3.0):
            for part in (0.0, 0.02, 0.04):
                p = dict(BASE)
                p["bk_look"] = look
                p["trail_atr"] = trail
                p["partial_at"] = part
                p["timeout_bars"] = 168 if tf == 60 else 84
                cfg = B.make_cfg(p)
                trs = {}
                for sym in PAIRS:
                    d, f = data(sym, tf)
                    sig = F.strategy_signals("breakout", d, f, p)
                    d2 = dict(d)
                    d2["_atr"] = f.atr
                    d2["_atr2"] = f.atr
                    trs[sym] = (d, B.E.simulate(d2, sig, cfg))
                alltr = [t for _, tr in trs.values() for t in tr]
                a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
                b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
                w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
                A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
                pos = sum(1 for _, tr in trs.values()
                          if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
                end = max(d["ts"][-1] for d, _ in trs.values()) + tf * 60_000
                pf = B.portfolio(trs, cfg, START, end, 3, 0.20, 1000.0)
                rows.append((tf, look, trail, part, A, T, W, pos, pf,
                             T["avg_bars"] if T.get("n") else 0))

rows.sort(key=lambda r: r[8]["ret_pct"], reverse=True)
print(f"{'tf':>3} {'look':>4} {'trail':>5} {'part':>4} | {'trR':>7} | "
      f"{'teR':>7} {'tePF':>5} | {'wR':>7} | {'MayDec':>8} {'DD':>5} "
      f"{'n':>4} | {'pos':>3} {'hold':>4}")
print("-" * 108)
for tf, look, trail, part, A, T, W, pos, pf, hold in rows[:24]:
    print(f"{tf:>3} {look:>4} {trail:>5.1f} {part:>4.2f} | {A['avg_R']:+7.3f} | "
          f"{T['avg_R']:+7.3f} {T.get('pf', 0):>5.2f} | {W['avg_R']:+7.3f} | "
          f"{pf['ret_pct']:>+7.1f}% {pf['maxdd_pct']:>4.1f}% {pf['n']:>4} | "
          f"{pos:>3}/8 {hold*tf/60:>3.0f}b")
print(f"\nconfigs {len(rows)} | "
      f"MayDec>50%: {sum(1 for r in rows if r[8]['ret_pct']>50)}/{len(rows)} | "
      f"MayDec>0 & test>0: {sum(1 for r in rows if r[8]['ret_pct']>0 and r[5]['avg_R']>0)}/{len(rows)}")
