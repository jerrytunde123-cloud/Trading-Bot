"""Tune trigger bias + exit on BTC across 1h/2h/4h (edge discovery)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

TFS = [60, 120, 240]
FAMS = ["sr", "sweep", "ob"]
BIASES = ["ltf", "both", "htf", "none"]
EXITS = [(2.0, 2.5, 0.5), (2.0, 1.5, 0.0), (1.5, 2.0, 0.5), (2.0, 3.0, 0.5)]
TO = {60: 24, 120: 12, 240: 6}

rows = []
for tf in TFS:
    d = F.load_pair("BTCUSDT", tf)
    f = F.add_features(d, htf_min=240)
    for fam in FAMS:
        for bias in BIASES:
            for atr, rr, part in EXITS:
                for to in (0, TO[tf]):
                    p = {"bias": bias, "htf": 240, "vol_mult": 0.0, "fng": "none",
                         "atr_mult": atr, "rr": rr, "partial_at": part,
                         "timeout_bars": to, "risk_frac": 0.01}
                    sig = F.strategy_signals(fam, d, f, p)
                    d2 = dict(d)
                    d2["_atr"] = f.atr
                    d2["_atr2"] = f.atr
                    tr = B.E.simulate(d2, sig, B.make_cfg(p))
                    a = [t for t in tr if t["ts"] < B.SPLIT_TS]
                    b = [t for t in tr if t["ts"] >= B.SPLIT_TS]
                    w = [t for t in tr if t["ts"] >= B.WINDOW_START]
                    if len(a) < 40 or len(b) < 20:
                        continue
                    cfg = B.make_cfg(p)
                    A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
                    rows.append((tf, fam, bias, atr, rr, part, to,
                                 A["n"], A["avg_R"], A["pf"],
                                 T["n"], T["avg_R"], T["pf"],
                                 W["n"], W["avg_R"]))

rows.sort(key=lambda r: min(r[8], r[11]), reverse=True)
print(f"{'tf':>3} {'fam':<7} {'bias':<6} {'atr':>3} {'rr':>3} {'pt':>3} {'to':>3} | "
      f"{'trN':>4} {'trR':>7} {'trPF':>5} | {'teN':>4} {'teR':>7} {'tePF':>5} | "
      f"{'wN':>4} {'wR':>7}")
print("-" * 100)
for r in rows[:30]:
    tf, fam, bias, atr, rr, part, to, an, ar, apf, bn, br, bpf, wn, wr = r
    print(f"{tf:>3} {fam:<7} {bias:<6} {atr:>3} {rr:>3} {part:>3} {to:>3} | "
          f"{an:>4} {ar:+7.3f} {apf:>5.2f} | {bn:>4} {br:+7.3f} {bpf:>5.2f} | "
          f"{wn:>4} {wr:+7.3f}")
print(f"\nconfigs evaluated: {len(rows)}")
