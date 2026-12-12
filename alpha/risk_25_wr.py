"""At 2.5% risk: can any filter/exit raise win rate AND cut drawdown
without giving up profitability? Focused on the only candidates that survived
the earlier screen (vol filter, 10R target, ADX, combos) and position count.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
PAIRS = F.available_pairs()
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_at": 0.0,
        "partial_frac": 0.5, "trail_atr": 0.0, "be_at": 0.0,
        "timeout_bars": 84, "fee": 0.0006, "bk_look": 10, "bk_buf": 0.0,
        "vol_mult": 0.0, "fng": "none", "max_leverage": 3.0, "risk_frac": 0.025}

VARIANTS = {
    "baseline": {},
    "vol>1.2x": {"vol_mult": 1.2},
    "target 10R": {"rr": 10.0},
    "vol + 10R": {"vol_mult": 1.2, "rr": 10.0},
    "ADX>15": {"min_adx": 15},
    "vol + ADX15": {"vol_mult": 1.2, "min_adx": 15},
    "vol + 10R + ADX15": {"vol_mult": 1.2, "rr": 10.0, "min_adx": 15},
}

D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}


def starts():
    out = []
    for y in range(2021, 2027):
        for m in range(1, 13):
            if (y, m) > (2026, 7):
                return out
            out.append(int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000))


def add_months(ts, n):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    y, m = d.year, d.month + n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


def one(over, maxpos):
    p = dict(BASE)
    p.update(over)
    c = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], Fd[s], p)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, c))
    alltr = [t for _, tr in trs.values() for t in tr]
    te = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    md = [t for t in alltr if t["ts"] >= START]
    T = B.E.metrics(te, c, 1)
    W = B.E.metrics(md, c, 1)
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    pf = B.portfolio(trs, c, START, end, maxpos, None, 1000.0)
    rets, dds, hits = [], [], 0
    for t0 in starts():
        q = B.portfolio(trs, c, t0, add_months(t0, 6), maxpos, None, 1000.0)
        if q["n"] == 0:
            continue
        rets.append(q["ret_pct"])
        dds.append(q["maxdd_pct"])
        if q["final"] >= 1500:
            hits += 1
    return {"T": T, "W": W, "pf": pf, "med": statistics.median(rets),
            "worst": min(rets), "mdd": statistics.median(dds),
            "wdd": max(dds), "hits": hits, "n": len(rets)}


rows = []
print(f"{'variant':<22}{'pos':>4} | {'WR':>6} {'avgR':>7} | {'MayRet':>8} {'MayDD':>6} "
      f"| {'med6':>7} {'mDD':>5} {'wDD':>5} | {'>=500':>7}")
print("-" * 100)
for name, over in VARIANTS.items():
    for pos in (2, 3):
        r = one(over, pos)
        rows.append((name, pos, r))
        print(f"{name:<22}{pos:>4} | {r['T']['wr']:>5.1f}% {r['T']['avg_R']:+7.3f} | "
              f"{r['pf']['ret_pct']:>+7.1f}% {r['pf']['maxdd_pct']:>5.1f}% | "
              f"{r['med']:>+6.1f}% {r['mdd']:>4.1f}% {r['wdd']:>4.1f}% | "
              f"{r['hits']:>3}/{r['n']:<3}", flush=True)

base3 = [r for n, p, r in rows if n == "baseline" and p == 3][0]
print("\nPareto check at 3 positions (WR up, profit not down, DD not up):")
for n, pos, r in rows:
    if pos != 3 or n == "baseline":
        continue
    if (r["T"]["wr"] >= base3["T"]["wr"] and r["med"] >= base3["med"]
            and r["mdd"] <= base3["mdd"]):
        print(f"  PASS {n}: WR {r['T']['wr']:.1f}% (base {base3['T']['wr']:.1f}%), "
              f"med {r['med']:+.1f}% (base {base3['med']:+.1f}%), "
              f"mDD {r['mdd']:.1f}% (base {base3['mdd']:.1f}%)")
