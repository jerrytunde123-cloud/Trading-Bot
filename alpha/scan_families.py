"""Stage-1 scan: which alpha families work, on which timeframe?

Evaluates each trigger family on BTC, reporting train / out-of-sample /
recent-window (2025-07+) expectancy. Intraday only.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

TFS = [30, 60, 120]
FAMILIES = ["sr", "trendline", "ob", "fvg", "sweep", "sr_ob", "all"]
BASE = {
    "bias": "htf", "htf": 240, "vol_mult": 0.0, "fng": "none",
    "atr_mult": 2.0, "rr": 2.5, "partial_at": 0.5, "risk_frac": 0.01,
}
TIMEOUT = {30: 32, 60: 24, 120: 12}

_cache = {}


def features_for(sym, tf, htf):
    key = (sym, tf, htf)
    if key not in _cache:
        d = F.load_pair(sym, tf)
        _cache[key] = (d, F.add_features(d, htf_min=htf))
    return _cache[key]


def eval_config(sym, tf, strat, p):
    d, f = features_for(sym, tf, p.get("htf", 240))
    sig = F.strategy_signals(strat, d, f, p)
    d2 = dict(d)
    d2["_atr"] = f.atr
    d2["_atr2"] = f.atr
    return d, B.E.simulate(d2, sig, B.make_cfg(p))


def periods(tr):
    a = [t for t in tr if t["ts"] < B.SPLIT_TS]
    b = [t for t in tr if t["ts"] >= B.SPLIT_TS]
    w = [t for t in tr if t["ts"] >= B.WINDOW_START]
    return a, b, w


print(f"{'tf':>3} {'family':<10} | {'trN':>4} {'trR':>7} {'trPF':>5} | "
      f"{'teN':>4} {'teR':>7} {'tePF':>5} | {'wN':>4} {'wR':>7}")
print("-" * 80)
for tf in TFS:
    for fam in FAMILIES:
        p = dict(BASE)
        p["timeout_bars"] = TIMEOUT[tf]
        d, tr = eval_config("BTCUSDT", tf, fam, p)
        a, b, w = periods(tr)
        cfg = B.make_cfg(p)
        A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
        print(f"{tf:>3} {fam:<10} | {A['n']:>4} {A['avg_R']:+7.3f} {A['pf']:>5.2f} | "
              f"{T['n']:>4} {T['avg_R']:+7.3f} {T['pf']:>5.2f} | "
              f"{W['n']:>4} {W['avg_R']:+7.3f}")
