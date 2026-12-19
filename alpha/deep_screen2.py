"""Batch 2: combine the profit-improving EMA filter with win-rate levers
(mild partials, wider stop, weekend filter) to hunt a true Pareto point.
Research only; production settings untouched.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest as B
import features as F

PAIRS = F.available_pairs()
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 10.0, "partial_at": 0.0,
        "partial_frac": 0.5, "trail_atr": 0.0, "be_at": 0.0,
        "timeout_bars": 84, "fee": 0.0006, "bk_look": 10, "bk_buf": 0.0,
        "vol_mult": 0.0, "fng": "none", "max_leverage": 3.0, "risk_frac": 0.015}
START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)

D, FE, SIG0, HOUR, DOW = {}, {}, {}, {}, {}
for s in PAIRS:
    d = F.load_pair(s, 120)
    f = F.add_features(d, htf_min=240, htf_mode="cross", htf_fast=20, htf_slow=50)
    D[s] = d
    FE[s] = f
    SIG0[s] = F.strategy_signals("breakout", d, f, BASE)
    HOUR[s] = [datetime.fromtimestamp(t / 1000, timezone.utc).hour for t in d["ts"]]
    DOW[s] = [datetime.fromtimestamp(t / 1000, timezone.utc).weekday() for t in d["ts"]]


def ema_d(f, i):
    if not f.ema_trend[i] or not f.atr[i]:
        return None
    return (f.close[i] - f.ema_trend[i]) / f.atr[i]


def K(name):
    parts = name.split("|")
    th = None
    for p in parts:
        if p.startswith("ema>="):
            th = float(p[5:])
    def fn(side, i, f, hr, dw):
        if th is not None:
            e = ema_d(f, i)
            if e is None or abs(e) < th:
                return False
        if "no_sun" in parts and dw == 6:
            return False
        if "no_mon_sun" in parts and dw in (0, 6):
            return False
        if "rvol_out" in parts:
            if not (f.rvol[i] < 0.8 or f.rvol[i] >= 1.5):
                return False
        return True
    return fn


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


def cal_halves():
    out = []
    for y in range(2021, 2027):
        out.append((int(datetime(y, 1, 1, tzinfo=timezone.utc).timestamp() * 1000),
                    int(datetime(y, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)))
        out.append((int(datetime(y, 7, 1, tzinfo=timezone.utc).timestamp() * 1000),
                    int(datetime(y + 1, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)))
    return out


def run(exit_over, keep_name=None):
    p = dict(BASE); p.update(exit_over)
    cfg = B.make_cfg(p)
    kf = K(keep_name) if keep_name else None
    trs = {}
    for s in PAIRS:
        sig = SIG0[s]
        if kf is not None:
            f = FE[s]
            sig = [(v if (v is not None and kf(v, i, f, HOUR[s][i], DOW[s][i])) else None)
                   for i, v in enumerate(sig)]
        d2 = dict(D[s]); d2["_atr"] = FE[s].atr; d2["_atr2"] = FE[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, cfg))
    alltr = [t for _, tr in trs.values() for t in tr]
    te = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    mfull = B.E.metrics(alltr, cfg, 1)
    mtest = B.E.metrics(te, cfg, 1) if te else {"n": 0}
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    pf = B.portfolio(trs, cfg, DAS, end, 3, None, 1000.0)
    may = B.portfolio(trs, cfg, START, end, 3, None, 1000.0)
    rets, dds, hits, neg = [], [], 0, 0
    for t0 in starts():
        q = B.portfolio(trs, cfg, t0, add_months(t0, 6), 3, None, 1000.0)
        if q["n"] == 0:
            continue
        rets.append(q["ret_pct"]); dds.append(q["maxdd_pct"])
        if q["final"] >= 1500: hits += 1
        if q["final"] < 1000: neg += 1
    hret = []
    for t0, t1 in cal_halves():
        q = B.portfolio(trs, cfg, t0, t1, 3, None, 1000.0)
        if q["n"]: hret.append(q["ret_pct"])
    return {"m": mfull, "mt": mtest, "pf": pf, "may": may,
            "med": statistics.median(rets), "mdd": statistics.median(dds),
            "wdd": max(dds), "hits": hits, "neg": neg, "nw": len(rets),
            "hmed": statistics.median(hret), "hmin": min(hret),
            "hneg": sum(1 for x in hret if x < 0)}


DAS = min(d["ts"][0] for d in D.values())

VARIANTS = [
    ("baseline", {}, None),
    ("ema0.9+no_sun", {}, "ema>=0.9|no_sun"),
    ("ema1.0+no_sun", {}, "ema>=1.0|no_sun"),
    ("ema1.1+no_sun", {}, "ema>=1.1|no_sun"),
    ("ema1.0+no_mon_sun", {}, "ema>=1.0|no_mon_sun"),
    ("ema1.0+stop2.5", {"atr_mult": 2.5}, "ema>=1.0"),
    ("ema1.0+no_sun+stop2.5", {"atr_mult": 2.5}, "ema>=1.0|no_sun"),
    ("no_mon_sun+stop2.5", {"atr_mult": 2.5}, "no_mon_sun"),
    ("ema1.0+p25@3R", {"partial_at": 0.3, "partial_frac": 0.25}, "ema>=1.0"),
    ("ema1.0+no_sun+p25@3R", {"partial_at": 0.3, "partial_frac": 0.25}, "ema>=1.0|no_sun"),
    ("ema1.0+no_sun+p33@4R", {"partial_at": 0.4, "partial_frac": 0.33}, "ema>=1.0|no_sun"),
    ("ema1.0+s2.5+p25@3R", {"atr_mult": 2.5, "partial_at": 0.3, "partial_frac": 0.25}, "ema>=1.0"),
    ("ema1.0+no_sun+rvol_out", {}, "ema>=1.0|no_sun|rvol_out"),
    ("ema1.0+no_sun+rr15", {"rr": 15.0}, "ema>=1.0|no_sun"),
    ("ema1.0+no_sun+to126", {"timeout_bars": 126}, "ema>=1.0|no_sun"),
    ("rvol_out+no_sun", {}, "rvol_out|no_sun"),
    ("ema1.0+no_sun+stop3.0", {"atr_mult": 3.0}, "ema>=1.0|no_sun"),
    ("ema1.0+no_sun+s2.5+p25", {"atr_mult": 2.5, "partial_at": 0.3, "partial_frac": 0.25}, "ema>=1.0|no_sun"),
]

print(f"{'variant':<24}{'n':>5} {'WR':>6} {'testWR':>7} {'avgR':>7} {'testR':>7} "
      f"{'PF':>5} | {'May':>7} {'DD':>5} | {'rollMed':>8} {'mDD':>5} {'wDD':>5} {'hit':>5} | "
      f"{'hMed':>7} {'hMin':>7} {'hNeg':>4}")
print("-" * 150)
rows = []
for name, exit_over, keep in VARIANTS:
    r = run(exit_over, keep)
    rows.append((name, r))
    m, mt, pf, may = r["m"], r["mt"], r["pf"], r["may"]
    print(f"{name:<24}{m['n']:>5} {m['wr']:>5.1f}% {mt.get('wr',0):>6.1f}% "
          f"{m['avg_R']:>+7.3f} {mt.get('avg_R',0):>+7.3f} {m['pf']:>5.2f} | "
          f"{may['ret_pct']:>+6.0f}% {may['maxdd_pct']:>4.0f}% | "
          f"{r['med']:>+7.1f}% {r['mdd']:>4.1f}% {r['wdd']:>4.1f}% {r['hits']:>2}/{r['nw']:<2} | "
          f"{r['hmed']:>+6.1f}% {r['hmin']:>+6.1f}% {r['hneg']:>2}/{len(cal_halves())}", flush=True)

base = dict(rows)["baseline"]
print("\nPareto-ish (WR up, May return up, rollMed up, mDD not up):")
for name, r in rows:
    if name == "baseline":
        continue
    if (r["m"]["wr"] >= base["m"]["wr"] and r["may"]["ret_pct"] >= base["may"]["ret_pct"]
            and r["med"] >= base["med"] and r["mdd"] <= base["mdd"] + 0.5):
        print(f"  {name}: WR {r['m']['wr']:.1f}% (+{r['m']['wr']-base['m']['wr']:.1f}), "
              f"May {r['may']['ret_pct']:+.0f}%, rollMed {r['med']:+.1f}%, "
              f"mDD {r['mdd']:.1f}%, calMin {r['hmin']:+.1f}%")
