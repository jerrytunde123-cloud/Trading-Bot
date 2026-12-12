"""Multi-pair / multi-timeframe research runner.

Runs a small set of candidate configurations across every complete pair and
reports train / out-of-sample / recent-window expectancy, how many pairs are
positive, and a 3-position portfolio with a 20% drawdown brake.

  python research.py                # default candidate set
  python research.py --tf 60 --family ob
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

BASE = {"bias": "htf", "htf": 240, "vol_mult": 0.0, "fng": "none",
        "atr_mult": 2.0, "rr": 3.0, "partial_at": 0.5, "partial_frac": 0.5,
        "timeout_bars": 24, "risk_frac": 0.01, "fee": 0.0006,
        "ob_disp": 1.0, "ob_look": 4, "ob_max_age": 50, "ob_reject": True}

CANDIDATES = [
    ("chosen 1h OB 4h-cross", 60, "ob",
     {"htf_mode": "cross", "htf_fast": 20, "htf_slow": 50, "bias": "htf",
      "rr": 3.0, "timeout_bars": 18}),
    ("1h OB fast-cross", 60, "ob",
     {"htf_mode": "cross", "htf_fast": 12, "htf_slow": 26, "bias": "htf",
      "rr": 2.5, "timeout_bars": 24}),
    ("2h pullback", 120, "pullback",
     {"htf_mode": "cross", "htf_fast": 20, "htf_slow": 50, "bias": "htf",
      "rr": 2.5, "timeout_bars": 24}),
    ("2h S/R", 120, "sr",
     {"htf_mode": "trend", "htf_fast": 50, "htf_slow": 100, "bias": "both",
      "rr": 3.0, "timeout_bars": 0}),
    ("2h sweep", 120, "sweep",
     {"htf_mode": "trend", "htf_fast": 20, "htf_slow": 50, "bias": "both",
      "rr": 3.0, "timeout_bars": 24}),
]

FEAT_CACHE = {}


def features(sym, tf, p):
    key = (sym, tf, p["htf_mode"], p["htf_fast"], p["htf_slow"])
    if key not in FEAT_CACHE:
        d = F.load_pair(sym, tf)
        FEAT_CACHE[key] = (d, F.add_features(
            d, htf_min=p["htf"], htf_mode=p["htf_mode"],
            htf_fast=p["htf_fast"], htf_slow=p["htf_slow"]))
    return FEAT_CACHE[key]


def run(name, tf, fam, extra, pairs):
    p = dict(BASE)
    p.update(extra)
    cfg = B.make_cfg(p)
    trs = {}
    for sym in pairs:
        d, f = features(sym, tf, p)
        sig = F.strategy_signals(fam, d, f, p)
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
    pf_w = B.portfolio(trs, cfg, B.WINDOW_START, int(1.8e12), 3, 0.20)
    pf_te = B.portfolio(trs, cfg, B.SPLIT_TS, int(1.8e12), 3, 0.20)
    print(f"\n=== {name}  ({tf}m {fam})")
    print(f"  train n={A['n']:>4} R={A['avg_R']:+.3f} PF={A.get('pf', 0):.2f} | "
          f"test n={T['n']:>4} R={T['avg_R']:+.3f} PF={T.get('pf', 0):.2f} | "
          f"window n={W['n']:>4} R={W['avg_R']:+.3f} PF={W.get('pf', 0):.2f}")
    print(f"  positive pairs: test {pos_te}/{len(trs)} window {pos_w}/{len(trs)}"
          f" | hold ~{T['avg_bars'] * tf / 60:.0f}h")
    print(f"  portfolio 2025+ ret={pf_te['ret_pct']:+.1f}% "
          f"dd={pf_te['maxdd_pct']:.1f}% n={pf_te['n']} | "
          f"2025-07+ ret={pf_w['ret_pct']:+.1f}% "
          f"dd={pf_w['maxdd_pct']:.1f}% n={pf_w['n']}")
    return {"name": name, "tf": tf, "family": fam, "train": A, "test": T,
            "window": W, "pos_test": pos_te, "pos_window": pos_w,
            "portfolio_test": pf_te, "portfolio_window": pf_w}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", type=int, help="only this timeframe")
    ap.add_argument("--family", help="only this family")
    ap.add_argument("--pairs", help="comma separated symbols")
    args = ap.parse_args()

    pairs = (args.pairs.split(",") if args.pairs else F.available_pairs())
    print("pairs:", ", ".join(pairs))
    print(f"train < 2025-01-01 | test >= 2025-01-01 | "
          f"window >= 2025-07-01")

    for name, tf, fam, extra in CANDIDATES:
        if args.tf and tf != args.tf:
            continue
        if args.family and fam != args.family:
            continue
        run(name, tf, fam, extra, pairs)


if __name__ == "__main__":
    main()
