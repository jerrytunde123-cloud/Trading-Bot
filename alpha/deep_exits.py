"""Deep exit research: can trailing / asymmetric payoffs lift expectancy enough?

Evaluates, across all 8 pairs, the current fixed-3R exit against trailing-stop
and let-winners-run variants, and reports the exact May-Dec 2026 $1k window.
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)

BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 3.0, "partial_at": 0.5,
        "partial_frac": 0.5, "timeout_bars": 18, "be_at": 0.0,
        "trail_atr": 0.0, "vol_mult": 0.0, "fng": "none",
        "risk_frac": 0.01, "fee": 0.0006, "ob_disp": 1.0, "ob_look": 4,
        "ob_max_age": 50, "ob_reject": True, "max_leverage": 3.0}

FAMS = {
    "ob": {"bias": "htf"},
    "breakout": {"bias": "htf", "bk_look": 20},
    "pullback": {"bias": "htf"},
    "sr": {"bias": "both"},
}

# name -> exit overrides
EXITS = {
    "fixed3 (current)": {"rr": 3.0, "partial_at": 0.5, "timeout_bars": 18},
    "fixed5": {"rr": 5.0, "partial_at": 0.0, "timeout_bars": 72},
    "trail2": {"rr": 50.0, "partial_at": 0.0, "trail_atr": 2.0,
               "timeout_bars": 168},
    "trail3": {"rr": 50.0, "partial_at": 0.0, "trail_atr": 3.0,
               "timeout_bars": 168},
    "part1R+trail2": {"rr": 50.0, "partial_at": 0.02, "trail_atr": 2.0,
                      "timeout_bars": 168},
    "BE1R+trail2": {"rr": 50.0, "partial_at": 0.0, "be_at": 0.02,
                    "trail_atr": 2.0, "timeout_bars": 168},
}

PAIRS = F.available_pairs()
feat = {}
sig_cache = {}
for sym in PAIRS:
    d = F.load_pair(sym, 60)
    f = F.add_features(d, htf_min=240, htf_mode="cross", htf_fast=20,
                       htf_slow=50)
    feat[sym] = (d, f)

rows = []
for fam, fam_over in FAMS.items():
    for ex_name, ex in EXITS.items():
        p = dict(BASE)
        p.update(fam_over)
        p.update(ex)
        cfg = B.make_cfg(p)
        trs = {}
        for sym in PAIRS:
            d, f = feat[sym]
            key = (sym, fam)
            if key not in sig_cache:
                sig_cache[key] = F.strategy_signals(fam, d, f, p)
            d2 = dict(d)
            d2["_atr"] = f.atr
            d2["_atr2"] = f.atr
            trs[sym] = (d, B.E.simulate(d2, sig_cache[key], cfg))
        alltr = [t for _, tr in trs.values() for t in tr]
        a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
        b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
        w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
        A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
        pos_te = sum(1 for _, tr in trs.values()
                     if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
        # exact May-Dec 2026 $1k window
        end = max(d["ts"][-1] for d, _ in trs.values()) + 3_600_000
        pf = B.portfolio(trs, cfg, START, end, 3, 0.20, 1000.0)
        rows.append((fam, ex_name, A, T, W, pos_te, pf,
                     T["avg_bars"] * 60 / 60 if T.get("n") else 0))

rows.sort(key=lambda r: r[6]["ret_pct"], reverse=True)
print(f"{'fam':<9} {'exit':<16} | {'trR':>7} | {'teR':>7} {'tePF':>5} | "
      f"{'wR':>7} | {'MayDec':>8} {'DD':>5} {'n':>4} | {'hold':>5}")
print("-" * 96)
for fam, ex, A, T, W, pt, pf, hold in rows:
    print(f"{fam:<9} {ex:<16} | {A['avg_R']:+7.3f} | {T['avg_R']:+7.3f} "
          f"{T.get('pf', 0):>5.2f} | {W['avg_R']:+7.3f} | "
          f"{pf['ret_pct']:>+7.1f}% {pf['maxdd_pct']:>4.1f}% {pf['n']:>4} | "
          f"{hold:>4.0f}b")
print("\nMayDec = $1000 live-style portfolio, 1% risk, 3 positions, 20% brake")
