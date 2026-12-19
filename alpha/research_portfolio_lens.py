"""Portfolio-level lens: slot effects, realized R, geometric half growth."""
import os, sys, json, statistics, math
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R
import research_early_val2 as V

R.load()
RAW, P0 = R.RAW, R.CFG0
START, END_TS = V.START, V.END_TS
SPLIT = B.SPLIT_TS

CANDS = {
    "baseline": (None, {}),
    "rvol1.2+e36/1.5": (1.2, {"early_exit_bars": 36, "early_exit_if_mfe_below": 1.5}),
    "rvol1.2+e36/2.0": (1.2, {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0}),
    "e36/2.0": (None, {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0}),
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

def build(thr, over):
    p = dict(P0); p.update(over)
    cfg = B.make_cfg(p)
    trs, alltr = {}, []
    for sym, r in RAW.items():
        tr = R.simulate_ext(r["d2"], sigs_for(thr)[sym], p)
        trs[sym] = (r["d2"], tr); alltr.extend(tr)
    return cfg, trs, alltr

def port_detail(trs, cfg, t0, t1, max_pos=3, risk=0.015, start=1000.0):
    cfg.risk_frac = risk
    q = V.portfolio_fixed(trs, cfg, t0, t1, max_pos, None, start)
    realized = q["realized"]
    return dict(n=q["n"], skipped=q["skipped"], wr=q["wr"], ret=q["ret_pct"],
                dd=q["maxdd_pct"], final=q["final"],
                sumR=sum(x[2]["R"] for x in realized),
                wins=sum(1 for x in realized if x[2]["R"] > 0),
                top10=sum(sorted((x[2]["R"] for x in realized), reverse=True)[:10]))

for name, (thr, over) in CANDS.items():
    cfg, trs, alltr = build(thr, over)
    print(f"\n===== {name} =====")
    for lab, t0, t1 in [("MayDec26", START, END_TS)] + [(h[0], h[1], h[2]) for h in V.HALVES]:
        for risk in (0.015, 0.025):
            q = port_detail(trs, cfg, t0, t1, 3, risk)
            if lab == "MayDec26":
                q9 = port_detail(trs, cfg, t0, t1, 99, risk)
                print(f"  {lab} r{risk*1000:.0f}: slots3 ret {q['ret']:+.1f}% dd{q['dd']:.1f} n{q['n']} skip{q['skipped']} sumR{q['sumR']:+.1f} wr{q['wr']:.1f} | "
                      f"slots99 ret {q9['ret']:+.1f}% sumR{q9['sumR']:+.1f} n{q9['n']} wr{q9['wr']:.1f}")
    # geometric mean of half growth at 1.5 and 2.5, and excluding 2021H1
    for risk in (0.015, 0.025):
        hs = []
        for lab, t0, t1 in V.HALVES:
            q = port_detail(trs, cfg, t0, t1, 3, risk)
            if q["n"]:
                hs.append((lab, q["ret"]))
        g = math.exp(sum(math.log(1 + r/100) for _, r in hs)/len(hs)) - 1
        hs2 = [(l, r) for l, r in hs if l != "2021 H1"]
        g2 = math.exp(sum(math.log(1 + r/100) for _, r in hs2)/len(hs2)) - 1
        print(f"  half geo r{risk*1000:.0f}: all {g*100:+.1f}%  ex2021H1 {g2*100:+.1f}%  "
              f"median {statistics.median(r for _,r in hs):+.1f}%")
