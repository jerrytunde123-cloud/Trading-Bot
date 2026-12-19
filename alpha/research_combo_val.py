"""Broad portfolio validation for entry-filter + early-exit combinations."""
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

FILTERS = {
    "base": lambda r: True,
    "rvol>=1.2": lambda r: r["rvol"] >= 1.2,
    "rsi>=58": lambda r: r["rel_rsi"] >= 58,
    "close>=0.6": lambda r: r["close_pos"] >= 0.6,
    "body>=0.5": lambda r: r["body"] >= 0.5,
    "hour!0-6": lambda r: not (0 <= r["hour"] < 6),
    "rsi+close": lambda r: r["rel_rsi"] >= 58 and r["close_pos"] >= 0.6,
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


def build(fname, ename, fee=None):
    p = dict(P0)
    p.update(EARLY[ename])
    if fee is not None:
        p["fee"] = fee
    cfg = B.make_cfg(p)
    trs, alltr = {}, []
    for sym, r in RAW.items():
        tr = R.simulate_ext(r["d2"], SIGS_F[fname][sym], p)
        trs[sym] = (r["d2"], tr)
        alltr.extend(tr)
    return cfg, trs, alltr


def trade_summary(alltr, cfg):
    def met(ts):
        m = E.metrics(ts, cfg, 1)
        return m
    m = met(alltr)
    mi = met([t for t in alltr if t["ts"] < SPLIT])
    mo = met([t for t in alltr if t["ts"] >= SPLIT])
    return {"n": m["n"], "wr": m["wr"], "avgR": m["avg_R"], "pf": m["pf"],
            "sumR": m["avg_R"] * m["n"],
            "oos_n": mo["n"], "oos_wr": mo["wr"], "oos_R": mo["avg_R"],
            "oos_sumR": mo["avg_R"] * mo["n"],
            "is_n": mi["n"], "is_wr": mi["wr"], "is_R": mi["avg_R"],
            "is_sumR": mi["avg_R"] * mi["n"]}


def yearly(alltr):
    out = {}
    for t in alltr:
        y = datetime.fromtimestamp(t["ts"] / 1000, timezone.utc).year
        out.setdefault(y, []).append(t)
    return {y: {"n": len(v), "wr": 100 * sum(1 for x in v if x["R"] > 0) / len(v),
                "sumR": sum(x["R"] for x in v)} for y, v in sorted(out.items())}


def per_pair(trs):
    out = {}
    for sym, (d, tr) in trs.items():
        if not tr:
            continue
        out[sym] = {"n": len(tr), "wr": 100 * sum(1 for t in tr if t["R"] > 0) / len(tr),
                    "sumR": sum(t["R"] for t in tr)}
    return out


CANDS = [
    ("base", "none"),
    ("base", "e36/2.0"),
    ("rvol>=1.2", "none"),
    ("rvol>=1.2", "e36/2.0"),
    ("rvol>=1.2", "e42/2.0"),
    ("rvol>=1.2", "e36/1.5"),
    ("rsi+close", "e48/2.0"),
    ("hour+body", "e48/1.0"),
    ("body>=0.5", "e36/2.0"),
    ("rsi>=58", "e36/2.0"),
    ("close>=0.6", "e36/2.0"),
    ("hour!0-6", "e36/2.0"),
]

out = {}
for i, (fname, ename) in enumerate(CANDS, 1):
    t0 = time.time()
    cfg, trs, alltr = build(fname, ename)
    key = f"{fname}|{ename}"
    r = {"filter": fname, "early": ename,
         "trades": trade_summary(alltr, cfg),
         "yearly": yearly(alltr),
         "pairs": per_pair(trs)}
    for risk in (0.015, 0.025):
        r[f"r{int(risk*1000)}"] = V.portfolio_stats(trs, cfg, risk)
    cfg2, trs2, alltr2 = build(fname, ename, fee=0.0012)
    r["fee2"] = trade_summary(alltr2, cfg2)
    cfg2.risk_frac = 0.015
    r["fee2"]["may_ret15"] = V.portfolio_fixed(trs2, cfg2, START, END_TS, 3, None, 1000.0)["ret_pct"]
    out[key] = r
    t = r["trades"]; p15 = r["r15"]; p25 = r["r25"]
    print(f"[{i}/{len(CANDS)}] {key:<22} {time.time()-t0:4.1f}s | n={t['n']:>4} WR={t['wr']:>5.1f}% "
          f"avgR={t['avgR']:>+6.3f} sumR={t['sumR']:>+5.0f} OOS {t['oos_n']:>4}/{t['oos_wr']:>5.1f}%/"
          f"{t['oos_R']:>+6.3f}/{t['oos_sumR']:>+4.0f} | May15 {p15['may_ret']:>+6.1f}% dd{p15['may_dd']:>4.1f} "
          f"wr{p15['may_wr']:>4.1f} | rMed15 {p15['roll_med']:>+5.0f}% rMin15 {p15['roll_min']:>+5.0f}% "
          f"hMed15 {p15['half_med']:>+5.0f}% hMin15 {p15['half_min']:>+5.0f}%", flush=True)

json.dump(out, open(os.path.join(HERE, "research_combo_val.json"), "w"), indent=1)
print("\n=== TRADE LEVEL ===")
print(f"{'candidate':<22}{'n':>5}{'WR':>7}{'avgR':>8}{'PF':>6}{'sumR':>7} | {'OOS_wr':>7}{'OOS_R':>8}{'OOS_sum':>8} | {'fee2WR':>7}{'fee2R':>8}{'fee2May':>8}")
for k, r in out.items():
    t = r["trades"]; f = r["fee2"]
    print(f"{k:<22}{t['n']:>5}{t['wr']:>6.1f}%{t['avgR']:>+8.3f}{t['pf']:>6.2f}{t['sumR']:>+7.0f} | "
          f"{t['oos_wr']:>6.1f}%{t['oos_R']:>+8.3f}{t['oos_sumR']:>+8.0f} | "
          f"{f['wr']:>6.1f}%{f['avgR']:>+8.3f}{f['may_ret15']:>+7.0f}%")

for rk, lab in (("r15", "1.5%"), ("r25", "2.5%")):
    print(f"\n=== PORTFOLIO {lab} (FIXED) ===")
    print(f"{'candidate':<22}{'May%':>8}{'DD%':>6}{'MayWR':>7} | {'rMed%':>7}{'rMin%':>7}{'rPos':>6}{'hit50':>7} | {'hMed%':>7}{'hMin%':>7}{'hNeg':>5}{'hWR':>6}")
    for k, r in out.items():
        q = r[rk]
        print(f"{k:<22}{q['may_ret']:>+7.0f}%{q['may_dd']:>5.1f}%{q['may_wr']:>6.1f}% | "
              f"{q['roll_med']:>+6.0f}%{q['roll_min']:>+6.0f}%{q['roll_pos']:>3}/{q['roll_n']:<2} "
              f"{q['roll_hits']:>3}/{q['roll_n']:<2} | {q['half_med']:>+6.0f}%{q['half_min']:>+6.0f}%"
              f"{q['half_neg']:>4} {q['half_wr_med']:>5.1f}%")

base = out["base|none"]
print("\n=== HALVES vs BASELINE (1.5% ret / WR, 2.5% ret) ===")
labs = [h["label"] for h in base["r15"]["halves"]]
for k, r in out.items():
    if k == "base|none":
        continue
    for rk in ("r15", "r25"):
        hs = r[rk]["halves"]; bh = base[rk]["halves"]
        diffs = [a["ret"] - b["ret"] for a, b in zip(hs, bh)]
        wrd = [a["wr"] - b["wr"] for a, b in zip(hs, bh)]
        print(f"{k:<22} {rk}: retBeat {sum(1 for d in diffs if d>0)}/{len(diffs)} "
              f"WRBeat {sum(1 for d in wrd if d>0)}/{len(wrd)} avgRetDiff {statistics.mean(diffs):>+7.1f}% "
              f"avgWRDiff {statistics.mean(wrd):>+4.1f}pp")

print("\n=== PER-PAIR (n / WR / sumR) ===")
for k, r in out.items():
    ps = r["pairs"]
    print(k)
    print("  " + "  ".join(f"{s.replace('USDT','')}:{v['n']}/{v['wr']:.0f}%/{v['sumR']:+.0f}" for s, v in ps.items()))

print("\n=== YEARLY (WR / sumR) ===")
for k, r in out.items():
    y = r["yearly"]
    print(f"{k:<22} " + " ".join(f"{yy}:{v['wr']:.0f}%/{v['sumR']:+.0f}" for yy, v in y.items()))
