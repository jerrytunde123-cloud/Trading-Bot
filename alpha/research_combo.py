"""Entry-quality filters combined with the early-exit throughput rule."""
import os, sys, json, time, statistics
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R
from research_early_val2 import portfolio_fixed

R.load()
RAW = R.RAW
P0 = R.CFG0
SPLIT = B.SPLIT_TS
START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
END_TS = max(r["d2"]["ts"][-1] for r in RAW.values()) + 2 * 3600000

FILTERS = {
    "base": lambda r: True,
    "body>=0.5": lambda r: r["body"] >= 0.5,
    "rsi>=58": lambda r: r["rel_rsi"] >= 58,
    "close>=0.6": lambda r: r["close_pos"] >= 0.6,
    "hour!0-6": lambda r: not (0 <= r["hour"] < 6),
    "rvol>=1.2": lambda r: r["rvol"] >= 1.2,
    "hadx<=20": lambda r: r["hadx"] <= 20,
    "atr_ratio>=1.25": lambda r: r["atr_ratio"] >= 1.25,
    "body+rsi": lambda r: r["body"] >= 0.5 and r["rel_rsi"] >= 58,
    "body+close": lambda r: r["body"] >= 0.5 and r["close_pos"] >= 0.6,
    "rsi+close": lambda r: r["rel_rsi"] >= 58 and r["close_pos"] >= 0.6,
    "body+rsi+close": lambda r: r["body"] >= 0.5 and r["rel_rsi"] >= 58 and r["close_pos"] >= 0.6,
    "hour+rvol": lambda r: (not (0 <= r["hour"] < 6)) and r["rvol"] >= 1.2,
    "hour+body": lambda r: (not (0 <= r["hour"] < 6)) and r["body"] >= 0.5,
}
EARLY = {
    "none": {},
    "e36/2.0": {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0},
    "e42/2.0": {"early_exit_bars": 42, "early_exit_if_mfe_below": 2.0},
    "e48/2.0": {"early_exit_bars": 48, "early_exit_if_mfe_below": 2.0},
    "e36/1.5": {"early_exit_bars": 36, "early_exit_if_mfe_below": 1.5},
    "e48/1.0": {"early_exit_bars": 48, "early_exit_if_mfe_below": 1.0},
}

# cache sig lists per filter
SIGS_F = {}
for fname, pred in FILTERS.items():
    sigs = {}
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and pred(row):
                sig[row["i"]] = row["side"]
        sigs[sym] = sig
    SIGS_F[fname] = sigs


def eval_combo(fname, ename, risk=0.015):
    p = dict(P0); p.update(EARLY[ename])
    cfg = B.make_cfg(p)
    trs = {}; alltr = []
    for sym, r in RAW.items():
        tr = R.simulate_ext(r["d2"], SIGS_F[fname][sym], p)
        trs[sym] = (r["d2"], tr)
        alltr.extend(tr)
    m = E.metrics(alltr, cfg, 1)
    oos = [t for t in alltr if t["ts"] >= SPLIT]
    mo = E.metrics(oos, cfg, 1)
    cfg.risk_frac = risk
    may = portfolio_fixed(trs, cfg, START, END_TS, 3, None, 1000.0)
    return {"filter": fname, "early": ename, "n": m["n"], "wr": m["wr"],
            "avgR": m["avg_R"], "pf": m["pf"], "sumR": m["avg_R"] * m["n"],
            "oos_n": mo["n"], "oos_wr": mo["wr"], "oos_R": mo["avg_R"],
            "oos_sumR": mo["avg_R"] * mo["n"],
            "may_ret": may["ret_pct"], "may_dd": may["maxdd_pct"],
            "may_wr": may["wr"], "may_n": may["n"]}


rows = []
t0 = time.time()
for fname in FILTERS:
    for ename in EARLY:
        r = eval_combo(fname, ename)
        rows.append(r)
print("done", len(rows), "in", round(time.time() - t0, 1), "s", flush=True)
json.dump(rows, open(os.path.join(HERE, "research_combo.json"), "w"), indent=1)
b = next(r for r in rows if r["filter"] == "base" and r["early"] == "none")
print(f"baseline n={b['n']} WR={b['wr']:.1f}% avgR={b['avgR']:+.3f} sumR={b['sumR']:+.0f} "
      f"OOS {b['oos_n']}/{b['oos_wr']:.1f}%/{b['oos_R']:+.3f}/{b['oos_sumR']:+.0f} "
      f"May {b['may_ret']:+.1f}%/{b['may_dd']:.1f}% WR {b['may_wr']:.1f}%")
print(f"\n{'filter':<20}{'early':<10}{'n':>5}{'WR':>7}{'avgR':>8}{'PF':>6}{'sumR':>7} | "
      f"{'OOS_n':>5}{'OOS_WR':>7}{'OOS_R':>8}{'OOS_sum':>8} | {'May%':>7}{'DD%':>5}{'MayWR':>7}")
for r in rows:
    print(f"{r['filter']:<20}{r['early']:<10}{r['n']:>5}{r['wr']:>6.1f}%{r['avgR']:>+8.3f}{r['pf']:>6.2f}{r['sumR']:>+7.0f} | "
          f"{r['oos_n']:>5}{r['oos_wr']:>6.1f}%{r['oos_R']:>+8.3f}{r['oos_sumR']:>+8.0f} | "
          f"{r['may_ret']:>+6.0f}%{r['may_dd']:>4.0f}%{r['may_wr']:>6.1f}%")
print("\nCandidates with WR>base, sumR>base, OOS WR>base:")
for r in rows:
    if r is b: continue
    if r["wr"] > b["wr"] and r["sumR"] > b["sumR"] and r["oos_wr"] > b["oos_wr"]:
        print(f"  {r['filter']:<20}{r['early']:<10} WR {r['wr']:.1f} avgR {r['avgR']:+.3f} sumR {r['sumR']:+.0f} "
              f"OOS {r['oos_wr']:.1f}/{r['oos_R']:+.3f}/{r['oos_sumR']:+.0f} May {r['may_ret']:+.0f}%/{r['may_dd']:.1f}%")
