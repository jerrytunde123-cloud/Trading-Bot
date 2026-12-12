"""Which conditions separate winning from losing intraday trades?

Runs a loose S/R trigger, then buckets trade outcomes by volume, ADX,
sentiment, hour-of-day, volatility and bias. Train vs test is shown side by side
so a filter only counts if it holds out of sample.
"""
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
TF = int(sys.argv[1]) if len(sys.argv) > 1 else 120
P = {"bias": "none", "htf": 240, "vol_mult": 0.0, "fng": "none",
     "atr_mult": 2.0, "rr": 2.5, "partial_at": 0.5, "timeout_bars": 24,
     "sr_tol": 0.4, "risk_frac": 0.01}

rows = []
for sym in PAIRS:
    d, f, tr = B.run_pair(sym, TF, "sr", P)
    atr_pct_sorted = sorted(x for x in f.atr_pct if x)
    qs = [atr_pct_sorted[int(len(atr_pct_sorted) * q)] for q in (0.25, 0.5, 0.75)]
    for t in tr:
        i = t["i_sig"]
        hh = (d["ts"][i] // 3600000) % 24
        rows.append({
            "ts": t["ts"], "R": t["R"], "side": t["side"],
            "rvol": min(f.rvol[i] or 0, 3.0), "adx": f.htf_adx[i] or 0,
            "fng": f.fng[i], "hour": hh, "atr": f.atr_pct[i],
            "bias": f.htf_bias[i],
            "q": sum(1 for q in qs if f.atr_pct[i] > q),
        })

tr_rows = [r for r in rows if r["ts"] < B.SPLIT_TS]
te_rows = [r for r in rows if r["ts"] >= B.SPLIT_TS]


def buck(v, edges):
    for k, e in enumerate(edges):
        if v < e:
            return k
    return len(edges)


def lab(v, edges, labels):
    return labels[buck(v, edges)]


def show(label, keyfn, order):
    print(f"\n{label}")
    print(f"  {'bucket':<16} {'trN':>5} {'trR':>7} {'teN':>5} {'teR':>7}")
    for b in order:
        a = [r["R"] for r in tr_rows if keyfn(r) == b]
        t = [r["R"] for r in te_rows if keyfn(r) == b]
        ar = sum(a) / len(a) if a else 0
        tr = sum(t) / len(t) if t else 0
        print(f"  {str(b):<16} {len(a):>5} {ar:+7.3f} {len(t):>5} {tr:+7.3f}")


print(f"TF={TF}m pairs={len(PAIRS)} trades train={len(tr_rows)} test={len(te_rows)}")
VOL_L = ["<0.8", "0.8-1.2", "1.2-1.8", "1.8-2.5", ">2.5"]
show("volume (rvol)",
     lambda r: lab(r["rvol"], (0.8, 1.2, 1.8, 2.5), VOL_L), VOL_L)
ADX_L = ["<15", "15-22", "22-30", "30-40", ">40"]
show("HTF ADX", lambda r: lab(r["adx"], (15, 22, 30, 40), ADX_L), ADX_L)
FNG_L = ["<20", "20-40", "40-60", "60-80", ">80"]
show("Fear&Greed",
     lambda r: lab(r["fng"] if r["fng"] is not None else 50,
                   (20, 40, 60, 80), FNG_L), FNG_L)
show("hour UTC", lambda r: ["00-05", "06-11", "12-17", "18-23"][r["hour"] // 6],
     ["00-05", "06-11", "12-17", "18-23"])
Q_L = ["Q1 low", "Q2", "Q3", "Q4 high"]
show("ATR% quartile", lambda r: Q_L[r["q"]], Q_L)
show("HTF bias", lambda r: ("aligned" if r["bias"] == r["side"] else
                            "neutral" if r["bias"] == 0 else "against"),
     ["aligned", "neutral", "against"])
show("side", lambda r: "long" if r["side"] == 1 else "short", ["long", "short"])
