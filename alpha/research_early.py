"""Focused sweep of conditional early-exit (throughput) rules on 2h breakout."""
import os, sys, json, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_exit as R
import engine as E, backtest as B

R.load()
# parity
cfg0 = B.make_cfg(R.CFG0)
sigs = R.SIGS
base_ref = {sym: E.simulate(r["d2"], sigs[sym], cfg0) for sym, r in R.RAW.items()}
diffs = 0
for sym, r in R.RAW.items():
    tr = R.simulate_ext(r["d2"], sigs[sym], dict(R.CFG0))
    if len(tr) != len(base_ref[sym]):
        diffs += 1; continue
    for x, y in zip(base_ref[sym], tr):
        if x["i_sig"] != y["i_sig"] or x["i_exit"] != y["i_exit"] or x["reason"] != y["reason"] or abs(x["R"] - y["R"]) > 1e-9:
            diffs += 1; break
print("parity diffs", diffs, flush=True)

variants = []
def add(name, over):
    variants.append((name, over))
for eb in (12, 18, 24, 30, 36, 42, 48, 54, 60, 66, 72):
    for thr in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0):
        add(f"mfe<{thr}@{eb}b", {"early_exit_bars": eb, "early_exit_if_mfe_below": thr})
    for curmax in (-0.5, -0.25, 0.0, 0.25, 0.5):
        add(f"cur<{curmax}@{eb}b", {"early_exit_bars": eb, "early_exit_if_cur_below": curmax})
    for thr in (1.0, 1.5, 2.0, 2.5):
        for curmax in (0.0, 0.25, 0.5):
            add(f"mfe<{thr}&cur<{curmax}@{eb}b", {"early_exit_bars": eb,
                "early_exit_if_mfe_below": thr, "early_exit_if_cur_below": curmax})
# timeout variants just in case
for t in (24, 30, 36, 42, 48, 54, 60, 72, 96, 120):
    add(f"timeout{t}", {"timeout_bars": t})

print("variants", len(variants), flush=True)
out = []
t0 = time.time()
base = None
for name, over in variants:
    r = R.run(name, over)
    out.append(r)
    if name == "baseline":
        base = r
for r in out:
    if r["name"] == "baseline":
        base = r
print("done", round(time.time() - t0, 1), "s", flush=True)
# baseline reference explicitly
b = R.run("baseline", {})
print(f"baseline n={b['n']} WR={b['wr']:.1f}% avgR={b['avgR']:+.3f} PF={b['pf']:.2f} sumR={b['sumR']:+.0f} OOS {b['oos_wr']:.1f}%/{b['oos_R']:+.3f}", flush=True)
json.dump({"baseline": b, "rows": out}, open(os.path.join(HERE, "research_early.json"), "w"), indent=1)
both = [r for r in out if r["wr"] > b["wr"] and r["sumR"] > b["sumR"]]
print(f"\nWR>base and sumR>base: {len(both)}")
print(f"{'variant':<28}{'n':>5}{'WR':>7}{'avgR':>8}{'PF':>6}{'sumR':>7}{'OOS_WR':>8}{'OOS_R':>8}{'OOS_sumR':>9}")
for r in sorted(both, key=lambda r: -r["sumR"])[:60]:
    oos_sum = r["oos_R"] * (r["n"] * (r["oos_wr"] / 100 if False else 0))  # placeholder unused
    print(f"{r['name']:<28}{r['n']:>5}{r['wr']:>6.1f}%{r['avgR']:>+8.3f}{r['pf']:>6.2f}{r['sumR']:>+7.0f}{r['oos_wr']:>7.1f}%{r['oos_R']:>+8.3f}")
both_oos = [r for r in both if r["oos_wr"] > b["oos_wr"] and r["oos_R"] > b["oos_R"]]
print(f"\nalso OOS WR>base and OOS avgR>base: {len(both_oos)}")
for r in sorted(both_oos, key=lambda r: -r["sumR"])[:40]:
    print(f"  {r['name']:<28} n={r['n']:>4} WR={r['wr']:>5.1f}% avgR={r['avgR']:>+6.3f} sumR={r['sumR']:>+6.0f} OOS {r['oos_wr']:>5.1f}%/{r['oos_R']:>+6.3f}")
