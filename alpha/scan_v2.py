"""Focused BTC scan over families x direction model x exit (intraday holds)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

TFS = {60: 24, 120: 12}
FAMS = ["pullback", "breakout", "sr", "sweep", "ob", "sr_ob"]
DIRS = [("cross", 12, 26), ("cross", 20, 50), ("trend", 20, 50),
        ("trend", 50, 100), ("none", 0, 0)]
EXITS = [(2.0, 2.5, 0.5), (2.5, 2.5, 0.5), (2.0, 3.0, 0.5),
         (1.5, 2.0, 0.0)]

_cache = {}


def feat(tf, mode, hf, hs):
    key = (tf, mode, hf, hs)
    if key not in _cache:
        d = F.load_pair("BTCUSDT", tf)
        _cache[key] = (d, F.add_features(d, htf_min=240, htf_mode=mode,
                                         htf_fast=hf or 50, htf_slow=hs or 100))
    return _cache[key]


rows = []
for tf, to in TFS.items():
    for mode, hf, hs in DIRS:
        d, f = feat(tf, mode, hf, hs)
        for fam in FAMS:
            for bias in ("htf", "both"):
                for atr, rr, part in EXITS:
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
                    if len(a) < 25 or len(b) < 12 or len(w) < 8:
                        continue
                    cfg = B.make_cfg(p)
                    A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
                    rows.append((tf, fam, mode, hf, hs, bias, atr, rr, part,
                                 A["n"], A["avg_R"], T["n"], T["avg_R"],
                                 W["n"], W["avg_R"], T["avg_bars"] * tf / 60))

rows.sort(key=lambda r: min(r[10], r[12], r[14]), reverse=True)
print(f"{'tf':>3} {'fam':<9} {'dir':<13} {'bias':<5} {'atr':>3} {'rr':>3} "
      f"{'pt':>3} | {'trN':>4} {'trR':>7} | {'teN':>4} {'teR':>7} | "
      f"{'wN':>3} {'wR':>7} | {'hold':>4} | score")
print("-" * 118)
for r in rows[:35]:
    tf, fam, mode, hf, hs, bias, atr, rr, part = r[:9]
    an, ar, bn, br, wn, wr, hold = r[9:]
    dirs = "none" if mode == "none" else f"{mode} {hf}/{hs}"
    print(f"{tf:>3} {fam:<9} {dirs:<13} {bias:<5} {atr:>3} {rr:>3} {part:>3} | "
          f"{an:>4} {ar:+7.3f} | {bn:>4} {br:+7.3f} | {wn:>3} {wr:+7.3f} | "
          f"{hold:>3.0f}h | {min(ar,br,wr):+.3f}")
print(f"\nconfigs: {len(rows)}")
