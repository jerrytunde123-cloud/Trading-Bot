"""Which higher-timeframe direction model best filters intraday entries?"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

DIRS = [
    ("trend", 50, 100), ("trend", 20, 50), ("cross", 12, 26),
    ("cross", 20, 50), ("slope", 50, 100),
]
TFS = [60, 120]
FAMS = ["sr", "ob", "sweep"]
EXITS = [(2.0, 2.0, 0.5), (2.0, 2.5, 0.5), (2.0, 3.0, 0.5)]
TO = {60: (24, 36), 120: (12, 24)}

_cache = {}


def feat(tf, mode, hf, hs):
    key = (tf, mode, hf, hs)
    if key not in _cache:
        d = F.load_pair("BTCUSDT", tf)
        _cache[key] = (d, F.add_features(d, htf_min=240, htf_mode=mode,
                                         htf_fast=hf, htf_slow=hs))
    return _cache[key]


rows = []
for tf in TFS:
    for mode, hf, hs in DIRS:
        d, f = feat(tf, mode, hf, hs)
        for fam in FAMS:
            for bias in ("htf", "both"):
                for atr, rr, part in EXITS:
                    for to in TO[tf]:
                        p = {"bias": bias, "htf": 240, "vol_mult": 0.0,
                             "fng": "none", "atr_mult": atr, "rr": rr,
                             "partial_at": part, "timeout_bars": to,
                             "htf_mode": mode, "htf_fast": hf, "htf_slow": hs}
                        sig = F.strategy_signals(fam, d, f, p)
                        d2 = dict(d)
                        d2["_atr"] = f.atr
                        d2["_atr2"] = f.atr
                        tr = B.E.simulate(d2, sig, B.make_cfg(p))
                        a = [t for t in tr if t["ts"] < B.SPLIT_TS]
                        b = [t for t in tr if t["ts"] >= B.SPLIT_TS]
                        w = [t for t in tr if t["ts"] >= B.WINDOW_START]
                        if len(a) < 30 or len(b) < 15:
                            continue
                        cfg = B.make_cfg(p)
                        A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
                        if W["n"] < 10:
                            continue
                        rows.append((tf, fam, mode, hf, hs, bias, rr, to,
                                     A["n"], A["avg_R"], T["n"], T["avg_R"],
                                     W["n"], W["avg_R"]))

rows.sort(key=lambda r: min(r[9], r[11]), reverse=True)
print(f"{'tf':>3} {'fam':<7} {'dir':<14} {'bias':<5} {'rr':>3} {'to':>3} | "
      f"{'trN':>4} {'trR':>7} | {'teN':>4} {'teR':>7} | {'wN':>4} {'wR':>7} | score")
print("-" * 108)
for r in rows[:30]:
    tf, fam, mode, hf, hs, bias, rr, to, an, ar, bn, br, wn, wr = r
    score = min(ar, br, wr)
    print(f"{tf:>3} {fam:<7} {mode+' '+str(hf)+'/'+str(hs):<14} {bias:<5} "
          f"{rr:>3} {to:>3} | {an:>4} {ar:+7.3f} | {bn:>4} {br:+7.3f} | "
          f"{wn:>4} {wr:+7.3f} | {score:+.3f}")
print(f"\nconfigs: {len(rows)}")
