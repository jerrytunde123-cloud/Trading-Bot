"""Threshold sensitivity for the volume-confirmation entry filter + early exit."""
import os, sys, json, statistics, time
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R
import research_early_val2 as V

R.load()
RAW, SIGS0, P0 = R.RAW, R.SIGS, R.CFG0
SPLIT = B.SPLIT_TS
START, END_TS = V.START, V.END_TS

EARLY = {
    "none": {},
    "e36/2.0": {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0},
    "e42/2.0": {"early_exit_bars": 42, "early_exit_if_mfe_below": 2.0},
}

def make_sigs(pred):
    sigs = {}
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and pred(row):
                sig[row["i"]] = row["side"]
        sigs[sym] = sig
    return sigs

def build(sigs, over):
    p = dict(P0); p.update(over)
    cfg = B.make_cfg(p)
    trs, alltr = {}, []
    for sym, r in RAW.items():
        tr = R.simulate_ext(r["d2"], sigs[sym], p)
        trs[sym] = (r["d2"], tr); alltr.extend(tr)
    return cfg, trs, alltr

def tsum(alltr, cfg):
    m = E.metrics(alltr, cfg, 1)
    oos = [t for t in alltr if t["ts"] >= SPLIT]
    mo = E.metrics(oos, cfg, 1)
    return dict(n=m["n"], wr=m["wr"], avgR=m["avg_R"], pf=m["pf"],
                sumR=m["avg_R"]*m["n"], oos_wr=mo["wr"], oos_R=mo["avg_R"],
                oos_sumR=mo["avg_R"]*mo["n"])

ROWS = []
def add(label, pred, ename):
    t0 = time.time()
    sigs = make_sigs(pred)
    cfg, trs, alltr = build(sigs, EARLY[ename])
    t = tsum(alltr, cfg)
    row = dict(label=label, early=ename, **t)
    for risk in (0.015, 0.025):
        q = V.portfolio_stats(trs, cfg, risk)
        row[f"r{int(risk*1000)}"] = q
    # halves beat vs baseline computed later
    ROWS.append(row)
    q15 = row["r15"]
    print(f"{label:<24}{ename:<9} n={t['n']:>4} WR={t['wr']:>5.1f} avgR={t['avgR']:>+6.3f} "
          f"sumR={t['sumR']:>+5.0f} OOS={t['oos_wr']:>4.1f}/{t['oos_R']:>+5.3f}/{t['oos_sumR']:>+4.0f} | "
          f"May15={q15['may_ret']:>+6.0f}%/{q15['may_dd']:>4.1f}%/{q15['may_wr']:>4.1f} "
          f"rMed={q15['roll_med']:>+4.0f} rMin={q15['roll_min']:>+4.0f} "
          f"hMed={q15['half_med']:>+4.0f} hMin={q15['half_min']:>+4.0f} ({time.time()-t0:.1f}s)", flush=True)

base_sigs = make_sigs(lambda r: True)
for ename in ("none", "e36/2.0"):
    add("base", lambda r: True, ename)
for thr in (1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6):
    add(f"rvol>={thr}", lambda r, thr=thr: r["rvol"] >= thr, "e36/2.0")
for thr in (1.1, 1.2, 1.3):
    add(f"rvol>={thr}", lambda r, thr=thr: r["rvol"] >= thr, "e42/2.0")
add("rvol>=1.2&body>=.5", lambda r: r["rvol"] >= 1.2 and r["body"] >= 0.5, "e36/2.0")
add("rvol>=1.2&hour!0-6", lambda r: r["rvol"] >= 1.2 and not (0 <= r["hour"] < 6), "e36/2.0")
add("rvol>=1.2&rsi>=58", lambda r: r["rvol"] >= 1.2 and r["rel_rsi"] >= 58, "e36/2.0")

base = ROWS[0]
print("\n=== HALVES BEAT vs base/none (1.5% and 2.5%) ===")
for row in ROWS:
    if row is base:
        continue
    parts = []
    for rk in ("r15", "r25"):
        hs = row[rk]["halves"]; bh = base[rk]["halves"]
        diffs = [a["ret"] - b["ret"] for a, b in zip(hs, bh)]
        wrd = [a["wr"] - b["wr"] for a, b in zip(hs, bh)]
        parts.append(f"{rk} retBeat {sum(1 for d in diffs if d>0)}/{len(diffs)} "
                     f"WRBeat {sum(1 for d in wrd if d>0)}/{len(wrd)} "
                     f"avgRet {statistics.mean(diffs):>+6.1f}% avgWR {statistics.mean(wrd):>+4.1f}pp")
    print(f"{row['label']:<24}{row['early']:<9} " + " | ".join(parts))
