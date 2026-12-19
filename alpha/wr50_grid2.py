"""Second win-rate grid: wider ATR stops x partial exits x timeouts.

Reuses the loaded dataset/evaluator from wr50_research.py. Goal: find
>=50% WR variants that retain more per-trade expectancy (avgR) and PF.
"""
import itertools
import json
import os
import sys
import time
from multiprocessing import get_context

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wr50_research as W

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    grid = {}
    for am, L, f, tb in itertools.product(
            [2.0, 2.25, 2.5, 2.75, 3.0],
            [0.5, 0.6, 0.75, 1.0],
            [0.10, 0.15, 0.20],
            [84, 96, 120]):
        name = f"s{am} p{int(f*100)}@{L}R T{tb}"
        grid[name] = {"atr_mult": am, "partial_at": L / 10.0,
                      "partial_frac": f, "timeout_bars": tb}
    print(f"variants: {len(grid)}", flush=True)
    t0 = time.time()
    ctx = get_context("fork")
    with ctx.Pool(6) as pool:
        rows = pool.map(W.task, list(grid.items()), chunksize=1)
    print(f"done in {time.time()-t0:.1f}s", flush=True)
    rows = [r for r in rows if "error" not in r]
    json.dump(rows, open(os.path.join(HERE, "wr50_grid2.json"), "w"), indent=1)

    ok = [r for r in rows if r["wr"] >= 50.0]
    print(f"\n>=50% WR variants: {len(ok)} / {len(rows)}")
    print(f"\n{'variant':<26} {'WR':>5} {'avgR':>6} {'PF':>4} {'tWR':>5} {'tR':>6} "
          f"{'May%':>7} {'DD%':>5} {'n':>5} pp")
    for r in sorted(ok, key=lambda r: r["avgR"], reverse=True)[:30]:
        print(f"{r['name']:<26} {r['wr']:>5.1f} {r['avgR']:>+6.3f} {r['pf']:>4.2f} "
              f"{r['tWR']:>5.1f} {r['tR']:>+6.3f} {r['may']:>+7.1f} {r['dd']:>5.1f} "
              f"{r['n']:>5} {r['pp']}/8")


if __name__ == "__main__":
    main()
