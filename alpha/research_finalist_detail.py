"""Detailed stats for the finalist family on data_ext."""
import os, sys, json, statistics
from datetime import datetime, timezone
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R
import research_early_val2 as V

R.load()
RAW, P0 = R.RAW, R.CFG0
SPLIT = B.SPLIT_TS
START, END_TS = V.START, V.END_TS
MAY = START

CANDS = {
    "baseline": (None, {}),
    "rvol1.2+e36/1.5": (1.2, {"early_exit_bars": 36, "early_exit_if_mfe_below": 1.5}),
    "rvol1.2+e36/2.0": (1.2, {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0}),
}

def sigs_for(thr):
    sigs = {}
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and (thr is None or row["rvol"] >= thr):
                sig[row["i"]] = row["side"]
        sigs[sym] = sig
    return sigs

def build(thr, over, fee=None):
    p = dict(P0); p.update(over)
    if fee is not None: p["fee"] = fee
    cfg = B.make_cfg(p)
    trs, alltr = {}, []
    for sym, r in RAW.items():
        tr = R.simulate_ext(r["d2"], sigs_for(thr)[sym], p)
        trs[sym] = (r["d2"], tr); alltr.extend(tr)
    return cfg, trs, alltr

def window_stats(tr, t0, t1):
    v = [t for t in tr if t0 <= t["ts"] < t1]
    if not v: return None
    return dict(n=len(v), wr=100*sum(1 for t in v if t["R"]>0)/len(v),
                avgR=sum(t["R"] for t in v)/len(v), sumR=sum(t["R"] for t in v),
                wins=sum(1 for t in v if t["R"]>0))

for name, (thr, over) in CANDS.items():
    cfg, trs, alltr = build(thr, over)
    print(f"\n===== {name} =====")
    m = E.metrics(alltr, cfg, 1)
    print(f"full n={m['n']} WR={m['wr']:.1f}% avgR={m['avg_R']:+.3f} PF={m['pf']:.2f} sumR={m['avg_R']*m['n']:+.0f}")
    print("reasons:", {k: sum(1 for t in alltr if t['reason']==k) for k in sorted(set(t['reason'] for t in alltr))})
    early=[t for t in alltr if t['reason']=='EARLY']
    if early:
        print(f"EARLY n={len(early)} WR={100*sum(1 for t in early if t['R']>0)/len(early):.1f}% "
              f"avgR={sum(t['R'] for t in early)/len(early):+.3f} sumR={sum(t['R'] for t in early):+.0f}")
    for lab,(t0,t1) in [("MayDec26",(MAY,END_TS)),("2026",(int(datetime(2026,1,1,tzinfo=timezone.utc).timestamp()*1000),END_TS)),
                        ("OOS25-26",(SPLIT,END_TS)),("IS20-24",(0,SPLIT))]:
        s=window_stats(alltr,t0,t1)
        print(f"  {lab}: n={s['n']} WR={s['wr']:.1f}% avgR={s['avgR']:+.3f} sumR={s['sumR']:+.0f}")
    # per pair
    print("  per pair:", "  ".join(f"{sym.replace('USDT','')}:{len(tr)}/{100*sum(1 for t in tr if t['R']>0)/max(len(tr),1):.0f}%/{sum(t['R'] for t in tr):+.0f}" for sym,(d,tr) in trs.items() if tr))
    # yearly
    yy=defaultdict(list)
    for t in alltr: yy[datetime.fromtimestamp(t['ts']/1000,timezone.utc).year].append(t)
    print("  yearly:", " ".join(f"{y}:{len(v)}/{100*sum(1 for t in v if t['R']>0)/len(v):.0f}%/{sum(t['R'] for t in v):+.0f}" for y,v in sorted(yy.items())))
    # fee x2
    cfg2, trs2, alltr2 = build(thr, over, fee=0.0012)
    m2=E.metrics(alltr2,cfg2,1)
    print(f"  fee2: n={m2['n']} WR={m2['wr']:.1f}% avgR={m2['avg_R']:+.3f} PF={m2['pf']:.2f} sumR={m2['avg_R']*m2['n']:+.0f}")
