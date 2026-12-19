"""Screen failed-breakout close-back-inside exits, alone and with early exit."""
import os, sys, json, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_exit as R
import engine as E, backtest as B

R.load()
cfg0 = B.make_cfg(R.CFG0)
base_ref = {sym: E.simulate(r["d2"], R.SIGS[sym], cfg0) for sym, r in R.RAW.items()}
diffs = 0
for sym, r in R.RAW.items():
    tr = R.simulate_ext(r["d2"], R.SIGS[sym], dict(R.CFG0))
    if len(tr) != len(base_ref[sym]):
        diffs += 1; continue
    for x, y in zip(base_ref[sym], tr):
        if x["i_sig"] != y["i_sig"] or x["i_exit"] != y["i_exit"] or x["reason"] != y["reason"] or abs(x["R"] - y["R"]) > 1e-9:
            diffs += 1; break
print("parity diffs", diffs, flush=True)
b = R.run("baseline", {})
print(f"baseline n={b['n']} WR={b['wr']:.1f}% avgR={b['avgR']:+.3f} sumR={b['sumR']:+.0f} OOS {b['oos_wr']:.1f}%/{b['oos_R']:+.3f}", flush=True)

variants = []
def add(name, over): variants.append((name, over))
for fbuf in (-0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.5, 0.8):
    for fmin in (1, 2, 4):
        for fmax in (0, 12, 24, 48):
            name = f"fail{fmin}-{fmax} buf{fbuf}"
            add(name, {"fail_exit_buf": fbuf, "fail_exit_min_bars": fmin,
                       "fail_exit_max_bars": fmax})
# with early exit
for early in ({"early_exit_bars": 42, "early_exit_if_mfe_below": 2.0},
              {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0},
              {"early_exit_bars": 48, "early_exit_if_mfe_below": 1.0}):
    for fbuf in (0.0, 0.1, 0.2, 0.3):
        for fmax in (0, 24):
            o = dict(early)
            o.update({"fail_exit_buf": fbuf, "fail_exit_min_bars": 1, "fail_exit_max_bars": fmax})
            add(f"early+{fbuf}/{fmax}", o)

print("variants", len(variants), flush=True)
out = []
t0 = time.time()
for i, (name, over) in enumerate(variants):
    r = R.run(name, over)
    out.append(r)
    if i % 40 == 0:
        print(f"  {i}/{len(variants)} {time.time()-t0:.0f}s", flush=True)
print("done", round(time.time()-t0, 1), "s", flush=True)
json.dump({"baseline": b, "rows": out}, open(os.path.join(HERE, "research_fail.json"), "w"), indent=1)
both = [r for r in out if r["wr"] > b["wr"] and r["sumR"] > b["sumR"]]
print(f"\nWR>base & sumR>base: {len(both)}")
print(f"{'variant':<28}{'n':>5}{'WR':>7}{'avgR':>8}{'PF':>6}{'sumR':>7}{'OOS_WR':>8}{'OOS_R':>8}  reasons")
for r in sorted(both, key=lambda r: -r["sumR"])[:40]:
    print(f"{r['name']:<28}{r['n']:>5}{r['wr']:>6.1f}%{r['avgR']:>+8.3f}{r['pf']:>6.2f}{r['sumR']:>+7.0f}{r['oos_wr']:>7.1f}%{r['oos_R']:>+8.3f}  {r['reason']}")
print("\nwith OOS WR>base & OOS avgR>base:")
for r in sorted([r for r in both if r["oos_wr"] > b["oos_wr"] and r["oos_R"] > b["oos_R"]], key=lambda r: -r["sumR"])[:30]:
    print(f"  {r['name']:<28}{r['n']:>5}{r['wr']:>6.1f}%{r['avgR']:>+8.3f}{r['sumR']:>+7.0f}{r['oos_wr']:>7.1f}%{r['oos_R']:>+8.3f}  {r['reason']}")
