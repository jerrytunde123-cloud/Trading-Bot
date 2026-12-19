"""Sensitivity of the finalist: volume filter x early-exit threshold/timing."""
import os, sys, json, statistics, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R
import research_early_val2 as V

R.load()
RAW, P0 = R.RAW, R.CFG0
SPLIT = B.SPLIT_TS
START, END_TS = V.START, V.END_TS

def make_sigs(pred):
    sigs = {}
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and pred(row):
                sig[row["i"]] = row["side"]
        sigs[sym] = sig
    return sigs

CACHE = {}
def get_sigs(thr):
    if thr not in CACHE:
        CACHE[thr] = make_sigs((lambda r, t=thr: r["rvol"] >= t) if thr else (lambda r: True))
    return CACHE[thr]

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
def add(label, thr, bars, mfe, cur=None):
    t0 = time.time()
    over = {"early_exit_bars": bars, "early_exit_if_mfe_below": mfe}
    if cur is not None:
        over["early_exit_if_cur_below"] = cur
    sigs = get_sigs(thr)
    cfg, trs, alltr = build(sigs, over)
    t = tsum(alltr, cfg)
    row = dict(label=label, thr=thr, bars=bars, mfe=mfe, cur=cur, **t)
    for risk in (0.015, 0.025):
        row[f"r{int(risk*1000)}"] = V.portfolio_stats(trs, cfg, risk)
    ROWS.append(row)
    q = row["r15"]; q2 = row["r25"]
    print(f"{label:<28} n={t['n']:>4} WR={t['wr']:>5.1f} avgR={t['avgR']:>+6.3f} sumR={t['sumR']:>+5.0f} "
          f"OOS={t['oos_wr']:>4.1f}/{t['oos_R']:>+5.3f}/{t['oos_sumR']:>+4.0f} | "
          f"May15={q['may_ret']:>+6.0f}%/{q['may_dd']:>4.1f}%/{q['may_wr']:>4.1f} "
          f"May25={q2['may_ret']:>+6.0f}%/{q2['may_dd']:>4.1f}% | "
          f"rMed={q['roll_med']:>+4.0f}/{q2['roll_med']:>+4.0f} "
          f"rMin={q['roll_min']:>+4.0f}/{q2['roll_min']:>+4.0f} "
          f"hMed={q['half_med']:>+4.0f}/{q2['half_med']:>+4.0f} "
          f"hMin={q['half_min']:>+4.0f}/{q2['half_min']:>+4.0f} ({time.time()-t0:.1f}s)", flush=True)

add("baseline", None, 0, None)
for thr in (1.1, 1.2, 1.3):
    for bars in (36, 42):
        for mfe in (1.25, 1.5, 1.75, 2.0):
            add(f"rvol>={thr} e{bars}/{mfe}", thr, bars, mfe)
for bars in (30, 33, 39, 45):
    add(f"rvol>=1.2 e{bars}/1.5", 1.2, bars, 1.5)

base = ROWS[0]
print("\n=== vs baseline ===")
for row in ROWS[1:]:
    parts = []
    for rk in ("r15", "r25"):
        hs = row[rk]["halves"]; bh = base[rk]["halves"]
        diffs = [a["ret"] - b["ret"] for a, b in zip(hs, bh)]
        wrd = [a["wr"] - b["wr"] for a, b in zip(hs, bh)]
        parts.append(f"{rk} retBeat {sum(1 for d in diffs if d>0)}/{len(diffs)} "
                     f"WRBeat {sum(1 for d in wrd if d>0)}/{len(wrd)} "
                     f"avgRet {statistics.mean(diffs):>+6.1f}% avgWR {statistics.mean(wrd):>+4.1f}pp")
    print(f"{row['label']:<28} " + " | ".join(parts))
