"""Clean timeframe x hold-duration grid after the trail_atr bug fix.

Strategy: breakout of prior N bars, 4h EMA(20/50) bias, 2xATR stop, 50R target
(i.e. effectively let it run), time stop after H days, optional partial at 1R.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

PAIRS = F.available_pairs()
START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_frac": 0.5,
        "be_at": 0.0, "trail_atr": 0.0, "vol_mult": 0.0, "fng": "none",
        "fee": 0.0006, "max_leverage": 3.0, "bk_buf": 0.0,
        "risk_frac": 0.01}

DATA, FEAT, SIG = {}, {}, {}


def data(tf):
    if tf not in DATA:
        DATA[tf] = {s: F.load_pair(s, tf) for s in PAIRS}
        FEAT[tf] = {s: F.add_features(DATA[tf][s], htf_min=240, htf_mode="cross",
                                      htf_fast=20, htf_slow=50)
                    for s in PAIRS}
    return DATA[tf], FEAT[tf]


def signals(tf, look):
    key = (tf, look)
    if key not in SIG:
        D, Fd = data(tf)
        p = dict(BASE, bk_look=look)
        SIG[key] = {s: F.strategy_signals("breakout", D[s], Fd[s], p)
                    for s in PAIRS}
    return SIG[key]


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


def one(tf, look, hold_days, partial):
    hold = max(1, round(hold_days * 24 * 60 / tf))
    p = dict(BASE, bk_look=look, timeout_bars=hold, partial_at=partial)
    c = B.make_cfg(p)
    D, Fd = data(tf)
    sg = signals(tf, look)
    trs = {}
    for s in PAIRS:
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sg[s], c))
    alltr = [t for _, tr in trs.values() for t in tr]
    te = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    rec = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    T = B.E.metrics(te, c, 1)
    R = B.E.metrics(rec, c, 1)
    pos = sum(1 for _, tr in trs.values()
              if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
    end = max(d["ts"][-1] for d, _ in trs.values()) + tf * 60_000
    pf = B.portfolio(trs, c, START, end, 3, 0.20, 1000.0)
    rets, dds, hits, ns = [], [], 0, []
    for t0 in starts():
        q = B.portfolio(trs, c, t0, add_months(t0, 6), 3, 0.20, 1000.0)
        if q["n"] == 0:
            continue
        rets.append(q["ret_pct"])
        dds.append(q["maxdd_pct"])
        ns.append(q["n"])
        if q["final"] >= 1500:
            hits += 1
    winR = sorted((t["R"] for _, tr in trs.values() for t in tr
                   if t["ts"] >= START), reverse=True)
    conc = (100 * sum(winR[:8]) / sum(winR)) if winR and sum(winR) else 0
    return {"tf": tf, "look": look, "days": hold_days, "part": partial,
            "teR": T["avg_R"], "recR": R["avg_R"], "pos": pos,
            "pf": pf, "med": statistics.median(rets), "worst": min(rets),
            "best": max(rets), "mdd": statistics.median(dds),
            "wdd": max(dds), "hits": hits, "nw": len(rets),
            "n": statistics.median(ns), "hold": hold * tf / 1440,
            "conc": conc}


rows = []
for tf in (60, 120, 240):
    for look in (10, 20, 40):
        if tf == 240 and look == 40:
            continue
        for days in (3, 5, 7, 10):
            for part in (0.0, 0.02):
                rows.append(one(tf, look, days, part))
    print(f"done tf={tf}", flush=True)

rows.sort(key=lambda r: r["med"], reverse=True)
print(f"\n{'tf':>3} {'look':>4} {'days':>4} {'part':>4} | {'teR':>6} {'recR':>6} "
      f"{'pos':>3} | {'MayDec':>7} {'DD':>5} {'n':>3} | {'med6':>6} {'worst':>6} "
      f"{'best':>6} | {'mDD':>5} {'wDD':>5} | {'>=500':>7} | {'conc':>4}")
print("-" * 136)
for r in rows[:30]:
    print(f"{r['tf']:>3} {r['look']:>4} {r['days']:>4.0f} {r['part']:>4.2f} | "
          f"{r['teR']:+6.3f} {r['recR']:+6.3f} {r['pos']:>2}/8 | "
          f"{r['pf']['ret_pct']:>+6.1f}% {r['pf']['maxdd_pct']:>4.1f}% "
          f"{r['pf']['n']:>3} | {r['med']:>+5.1f}% {r['worst']:>+5.1f}% "
          f"{r['best']:>+5.1f}% | {r['mdd']:>4.1f}% {r['wdd']:>4.1f}% | "
          f"{r['hits']:>3}/{r['nw']:<3} | {r['conc']:>3.0f}%")

# rank also by hit-rate with at least 6% median
print("\nBest hit-rate among configs with median >= +15%:")
alt = [r for r in rows if r["med"] >= 15]
alt.sort(key=lambda r: (r["hits"], r["med"]), reverse=True)
for r in alt[:12]:
    print(f"  tf{r['tf']} look{r['look']} {r['days']:.0f}d part{r['part']:.2f}: "
          f"med {r['med']:+.1f}% hits {r['hits']}/{r['nw']} "
          f"wDD {r['wdd']:.1f}% MayDec {r['pf']['ret_pct']:+.1f}%")
