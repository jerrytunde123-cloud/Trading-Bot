"""Win-rate vs profitability: is there a free lunch?

Tests partial exits, nearer targets, break-even stops, trailing, and
entry-quality filters on the deployed 2h breakout. Reports pooled win rate,
expectancy, May-Dec return/DD, and rolling 6-month median/DD at 1% risk.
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
        "vol_mult": 0.0, "fng": "none", "max_leverage": 3.0,
        "risk_frac": 0.01}

VARIANTS = {
    "baseline (50R hold)": {},
    "partial 1R": {"partial_at": 0.02},
    "partial 2R": {"partial_at": 0.04},
    "partial 3R": {"partial_at": 0.06},
    "target 3R": {"rr": 3.0},
    "target 5R": {"rr": 5.0},
    "target 10R": {"rr": 10.0},
    "BE at 1R": {"be_at": 0.02},
    "BE at 2R": {"be_at": 0.04},
    "BE at 3R": {"be_at": 0.06},
    "trail 3ATR": {"trail_atr": 3.0},
    "trail 3 + p1R": {"trail_atr": 3.0, "partial_at": 0.02},
    "close top 60%": {"bk_close": 0.6},
    "close top 70%": {"bk_close": 0.7},
    "body > 0.4ATR": {"bk_body": 0.4},
    "body > 0.6ATR": {"bk_body": 0.6},
    "close60 + vol1.2": {"bk_close": 0.6, "vol_mult": 1.2},
    "buffer 0.25ATR": {"bk_buf": 0.25},
    "bias both": {"bias": "both"},
    "ADX > 15": {"min_adx": 15},
    "vol > 1.2x": {"vol_mult": 1.2},
    "FNG avoid extremes": {"fng": "avoid_extremes"},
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


def one(over):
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
    rec = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    md = [t for t in alltr if t["ts"] >= START]
    T = B.E.metrics(te, c, 1)
    R = B.E.metrics(rec, c, 1)
    W = B.E.metrics(md, c, 1)
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    pf = B.portfolio(trs, c, START, end, 3, None, 1000.0)
    rets, dds, hits = [], [], 0
    for t0 in starts():
        q = B.portfolio(trs, c, t0, add_months(t0, 6), 3, None, 1000.0)
        if q["n"] == 0:
            continue
        rets.append(q["ret_pct"])
        dds.append(q["maxdd_pct"])
        if q["final"] >= 1500:
            hits += 1
    return {"T": T, "R": R, "W": W, "pf": pf,
            "med": statistics.median(rets), "worst": min(rets),
            "mdd": statistics.median(dds), "wdd": max(dds),
            "hits": hits, "n": len(rets), "ntr": T.get("n", 0)}


rows = []
for name, over in VARIANTS.items():
    r = one(over)
    rows.append((name, r))
    print(f"{name:<22} testWR {r['T']['wr']:>5.1f}% avgR {r['T']['avg_R']:+.3f} "
          f"PF {r['T']['pf']:.2f} | MayWR {r['W']['wr']:>5.1f}% "
          f"May {r['pf']['ret_pct']:>+6.1f}% dd{r['pf']['maxdd_pct']:>4.1f}% "
          f"| med6 {r['med']:>+6.1f}% mDD {r['mdd']:>4.1f}% "
          f"wDD {r['wdd']:>4.1f}% >=500 {r['hits']}/{r['n']}", flush=True)

print("\nSorted by median 6-month return:")
print(f"{'variant':<22} {'WR':>6} {'avgR':>7} {'PF':>5} | {'May':>7} {'DD':>5} "
      f"| {'med6':>7} {'mDD':>5} {'wDD':>5} | {'>=500':>6} | {'med/mDD':>7}")
print("-" * 110)
for name, r in sorted(rows, key=lambda x: x[1]["med"], reverse=True):
    ratio = r["med"] / r["mdd"] if r["mdd"] else 0
    print(f"{name:<22} {r['T']['wr']:>5.1f}% {r['T']['avg_R']:+7.3f} "
          f"{r['T']['pf']:>5.2f} | {r['pf']['ret_pct']:>+6.1f}% "
          f"{r['pf']['maxdd_pct']:>4.1f}% | {r['med']:>+6.1f}% "
          f"{r['mdd']:>4.1f}% {r['wdd']:>4.1f}% | {r['hits']:>3}/{r['n']:<3} "
          f"| {ratio:>6.2f}")

base = dict(rows)["baseline (50R hold)"]
print("\nHigher win-rate candidates that keep >=90% of baseline median:")
for name, r in sorted(rows, key=lambda x: x[1]["T"]["wr"], reverse=True):
    if (r["T"]["wr"] > base["T"]["wr"] and r["med"] >= 0.9 * base["med"]
            and r is not base):
        print(f"  {name}: WR {r['T']['wr']:.1f}% vs {base['T']['wr']:.1f}%, "
              f"med {r['med']:+.1f}% vs {base['med']:+.1f}%, "
              f"mDD {r['mdd']:.1f}% vs {base['mdd']:.1f}%")
