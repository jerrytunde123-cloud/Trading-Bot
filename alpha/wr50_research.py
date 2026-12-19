"""Win-rate research: can we reach >=50% WR without giving up profitability?

Loads the deployed 1.5%/10R filtered breakout signals once, then sweeps exit
management (partials + break-even, fixed targets, wider stops, trailing,
time stops) with multiprocessing. Prints frontier tables and saves JSON.
"""
import json, os, sys, time, itertools, statistics
from datetime import datetime, timezone
from multiprocessing import get_context

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest as B, features as F, engine as E

HERE = os.path.dirname(os.path.abspath(__file__))
START_TS = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
SPLIT_TS = B.SPLIT_TS
S = json.load(open(os.path.join(HERE, "settings.json")))
P0 = dict(S["strategy"])
RISK = S["risk_pct"]

DATA = {}
for sym in F.available_pairs():
    d = F.load_pair(sym, 120)
    f = F.add_features(d, htf_min=P0.get("htf", 240), htf_mode=P0.get("htf_mode", "cross"),
                       htf_fast=P0.get("htf_fast", 20), htf_slow=P0.get("htf_slow", 50))
    sig = F.strategy_signals("breakout", d, f, P0)
    d2 = dict(d); d2["_atr"] = f.atr; d2["_atr2"] = f.atr
    DATA[sym] = (d2, sig)
END_TS = max(d["ts"][-1] for d, _ in DATA.values()) + 2 * 3600000


def ev(name, over, risk=RISK):
    p = dict(P0); p.update(over); p["risk_frac"] = risk
    cfg = B.make_cfg(p)
    trs = {}
    all_tr = []
    for sym, (d2, sig) in DATA.items():
        tr = E.simulate(d2, sig, cfg)
        trs[sym] = (d2, tr)
        all_tr.extend(tr)
    m = E.metrics(all_tr, cfg, 1)
    test = [t for t in all_tr if t["ts"] >= SPLIT_TS]
    mt = E.metrics(test, cfg, 1)
    rec = [t for t in all_tr if t["ts"] >= START_TS]
    mr = E.metrics(rec, cfg, 1)
    pf = B.portfolio(trs, cfg, START_TS, END_TS, S.get("max_positions", 3), None, 1000.0)
    # per-pair expectancy positive count (full sample)
    pp = 0
    for sym, (d2, tr) in trs.items():
        if tr:
            mm = E.metrics(tr, cfg, 1)
            if mm["avg_R"] > 0:
                pp += 1
    return {"name": name, "over": over, "n": m["n"], "wr": m["wr"], "avgR": m["avg_R"],
            "pf": m["pf"], "tWR": mt["wr"], "tR": mt["avg_R"],
            "rWR": mr["wr"], "rR": mr["avg_R"],
            "may": pf["ret_pct"], "dd": pf["maxdd_pct"], "may_n": pf["n"],
            "pp": pp}


def task(args):
    name, over = args
    try:
        return ev(name, over)
    except Exception as e:
        return {"name": name, "error": f"{type(e).__name__}: {e}"}


def build_grid():
    g = {}
    # baseline
    g["baseline (10R, no partial)"] = {}
    # A: partial at L R with fraction f (BE stop auto on remainder)
    for L, f in itertools.product([0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0],
                                  [0.1, 0.15, 0.2, 0.25, 0.33, 0.5, 0.75]):
        g[f"10R partial {int(f*100)}% @{L}R"] = {"rr": 10.0, "partial_at": L / 10.0, "partial_frac": f}
    # B: fixed targets (no partial)
    for rr in [1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0, 7.5]:
        g[f"target {rr}R"] = {"rr": rr}
    # C: wider stops x targets
    for am, rr in itertools.product([2.25, 2.5, 2.75, 3.0, 3.5], [1.5, 2.0, 2.5, 3.0, 5.0, 10.0]):
        g[f"stop {am}ATR target {rr}R"] = {"atr_mult": am, "rr": rr}
    # D: trailing stops
    for tr in [1.0, 1.5, 2.0, 2.5, 3.0, 4.0]:
        g[f"trail {tr}ATR + 10R"] = {"trail_atr": tr, "rr": 10.0}
        g[f"trail {tr}ATR + 10R partial25%@0.5R"] = {"trail_atr": tr, "rr": 10.0, "partial_at": 0.05, "partial_frac": 0.25}
    # E: shorter / longer time stops
    for tb in [12, 18, 24, 36, 48, 60, 72, 96, 120, 168]:
        g[f"timeout {tb}b"] = {"timeout_bars": tb}
        g[f"timeout {tb}b partial25%@0.5R"] = {"timeout_bars": tb, "partial_at": 0.05, "partial_frac": 0.25}
    # F: BE without partial at various R (fraction of 10R)
    for b in [0.5, 0.75, 1.0, 1.5, 2.0, 3.0]:
        g[f"BE @{b}R (10R target)"] = {"be_at": b / 10.0}
        g[f"BE @{b}R partial25%@0.5R"] = {"be_at": b / 10.0, "partial_at": 0.05, "partial_frac": 0.25}
    return g


def main():
    grid = build_grid()
    print(f"variants: {len(grid)}", flush=True)
    t0 = time.time()
    ctx = get_context("fork")
    with ctx.Pool(6) as pool:
        rows = pool.map(task, list(grid.items()), chunksize=1)
    print(f"done in {time.time()-t0:.1f}s", flush=True)
    rows = [r for r in rows if "error" not in r]
    rows.sort(key=lambda r: r["wr"], reverse=True)
    json.dump(rows, open(os.path.join(HERE, "wr50_results.json"), "w"), indent=1)
    print(f"\n{'variant':<34} {'WR':>5} {'avgR':>6} {'tWR':>5} {'tR':>6} {'rWR':>5} {'May%':>7} {'DD%':>5} {'n':>5}")
    print("-" * 92)
    for r in rows[:45]:
        print(f"{r['name']:<34} {r['wr']:>5.1f} {r['avgR']:>+6.3f} {r['tWR']:>5.1f} {r['tR']:>+6.3f} "
              f"{r['rWR']:>5.1f} {r['may']:>+7.1f} {r['dd']:>5.1f} {r['n']:>5}")
    base = next(r for r in rows if r["name"].startswith("baseline"))
    ok = [r for r in rows if r["wr"] >= 50.0]
    print(f"\n>=50% WR variants: {len(ok)} of {len(rows)}; baseline WR {base['wr']:.1f}% avgR {base['avgR']:+.3f} med-proxy May {base['may']:+.1f}%")
    print("\nTop 20 >=50% WR by avgR:")
    for r in sorted(ok, key=lambda r: r["avgR"], reverse=True)[:20]:
        print(f"{r['name']:<34} WR {r['wr']:>5.1f}% avgR {r['avgR']:>+6.3f} pf {r['pf']:>4.2f} tWR {r['tWR']:>5.1f} "
              f"May {r['may']:>+7.1f}% dd {r['dd']:>4.1f}% n {r['n']:>5} pp {r['pp']}/8")
    print("\nTop 20 by May-Dec return:")
    for r in sorted(rows, key=lambda r: r["may"], reverse=True)[:20]:
        print(f"{r['name']:<34} WR {r['wr']:>5.1f}% avgR {r['avgR']:>+6.3f} May {r['may']:>+7.1f}% dd {r['dd']:>4.1f}% n {r['n']:>5}")


if __name__ == "__main__":
    main()
