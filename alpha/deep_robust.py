"""Robustness around the two promising levers (mild wider stop, tiny 4R
partial) on top of ema1.0+no_mon_sun. Research only.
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
    D[s] = d; FE[s] = f
    SIG0[s] = F.strategy_signals("breakout", d, f, BASE)
    HOUR[s] = [datetime.fromtimestamp(t / 1000, timezone.utc).hour for t in d["ts"]]
    DOW[s] = [datetime.fromtimestamp(t / 1000, timezone.utc).weekday() for t in d["ts"]]


def ema_d(f, i):
    if not f.ema_trend[i] or not f.atr[i]:
        return None
    return (f.close[i] - f.ema_trend[i]) / f.atr[i]


def keep(side, i, f, hr, dw):
    e = ema_d(f, i)
    return e is not None and abs(e) >= 1.0 and dw not in (0, 6)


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


def run(exit_over):
    p = dict(BASE); p.update(exit_over)
    cfg = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = [(v if (v is not None and keep(v, i, FE[s], HOUR[s][i], DOW[s][i])) else None)
               for i, v in enumerate(SIG0[s])]
        d2 = dict(D[s]); d2["_atr"] = FE[s].atr; d2["_atr2"] = FE[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, cfg))
    alltr = [t for _, tr in trs.values() for t in tr]
    te = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    m = B.E.metrics(alltr, cfg, 1); mt = B.E.metrics(te, cfg, 1)
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    may = B.portfolio(trs, cfg, START, end, 3, None, 1000.0)
    rets, dds, hits = [], [], 0
    for t0 in starts():
        q = B.portfolio(trs, cfg, t0, add_months(t0, 6), 3, None, 1000.0)
        if q["n"]:
            rets.append(q["ret_pct"]); dds.append(q["maxdd_pct"])
            if q["final"] >= 1500: hits += 1
    hs = []
    for t0, t1 in cal_halves():
        q = B.portfolio(trs, cfg, t0, t1, 3, None, 1000.0)
        if q["n"]: hs.append(q["ret_pct"])
    return {"m": m, "mt": mt, "may": may, "med": statistics.median(rets),
            "mdd": statistics.median(dds), "wdd": max(dds), "hits": hits, "n": len(rets),
            "hmed": statistics.median(hs), "hmin": min(hs),
            "hneg": sum(1 for x in hs if x < 0)}


VARIANTS = [
    ("stop2.0 (base)", {}),
    ("stop2.1", {"atr_mult": 2.1}),
    ("stop2.2", {"atr_mult": 2.2}),
    ("stop2.3", {"atr_mult": 2.3}),
    ("stop2.4", {"atr_mult": 2.4}),
    ("p10@4R", {"partial_at": 0.4, "partial_frac": 0.10}),
    ("p15@3R", {"partial_at": 0.3, "partial_frac": 0.15}),
    ("p15@4R", {"partial_at": 0.4, "partial_frac": 0.15}),
    ("p20@4R", {"partial_at": 0.4, "partial_frac": 0.20}),
    ("p15@6R", {"partial_at": 0.6, "partial_frac": 0.15}),
    ("stop2.2+p15@4R", {"atr_mult": 2.2, "partial_at": 0.4, "partial_frac": 0.15}),
]

print(f"{'variant':<20}{'n':>5} {'WR':>6} {'testWR':>7} {'avgR':>7} | "
      f"{'May':>7} {'DD':>5} | {'rollMed':>8} {'mDD':>5} {'wDD':>5} {'hit':>5} | "
      f"{'hMed':>7} {'hMin':>7} {'hNeg':>4}")
print("-" * 150)
for name, ex in VARIANTS:
    r = run(ex)
    m, mt, may = r["m"], r["mt"], r["may"]
    print(f"{name:<20}{m['n']:>5} {m['wr']:>5.1f}% {mt['wr']:>6.1f}% {m['avg_R']:>+7.3f} | "
          f"{may['ret_pct']:>+6.0f}% {may['maxdd_pct']:>4.0f}% | {r['med']:>+7.1f}% "
          f"{r['mdd']:>4.1f}% {r['wdd']:>4.1f}% {r['hits']:>2}/{r['n']:<2} | "
          f"{r['hmed']:>+6.1f}% {r['hmin']:>+6.1f}% {r['hneg']:>2}/{len(cal_halves())}", flush=True)
