"""Screen win-rate-improving filters and exits on the deployed breakout.

Reports trade-level WR/expectancy AND portfolio profitability/drawdown so we
can spot a genuine Pareto improvement (higher WR without lower profit).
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


# keep-filters: fn(side, i, f, hour, dow) -> bool
def K(name):
    def ema_ge(th):
        return lambda side, i, f, hr, dw: (ema_d(f, i) is not None and abs(ema_d(f, i)) >= th)
    def rvol_out():
        return lambda side, i, f, hr, dw: (f.rvol[i] < 0.8 or f.rvol[i] >= 1.5)
    def adx_lt20():
        return lambda side, i, f, hr, dw: (f.htf_adx[i] or 0) < 20
    def no_dow(bad):
        return lambda side, i, f, hr, dw: dw not in bad
    def long_only():
        return lambda side, i, f, hr, dw: side == 1
    def mom_side():
        return lambda side, i, f, hr, dw: ((side == 1 and (f.rsi[i] or 0) >= 55) or
                                           (side == -1 and (f.rsi[i] or 100) <= 45))
    def hour_avoid():
        return lambda side, i, f, hr, dw: hr not in (6, 7, 8)
    def atr_hi():
        return lambda side, i, f, hr, dw: (f.atr_pct[i] or 0) >= 0.010
    return {
        "ema>=0.8": ema_ge(0.8), "ema>=1.0": ema_ge(1.0), "ema>=1.5": ema_ge(1.5),
        "rvol_out_mid": rvol_out(), "adx<20": adx_lt20(),
        "no_sunday": no_dow({6}), "no_weekend": no_dow({5, 6}),
        "no_mon_sun": no_dow({0, 6}), "long_only": long_only(),
        "mom_side": mom_side(), "hour_avoid_6_9": hour_avoid(),
        "atr>=1.0%": atr_hi(),
    }[name]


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


def run(exit_over, keep=None):
    p = dict(BASE); p.update(exit_over)
    cfg = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        sig = SIG0[s]
        if keep is not None:
            f = FE[s]
            sig = [(v if (v is not None and keep(v, i, f, HOUR[s][i], DOW[s][i])) else None)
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
    ("ema>=0.8", {}, "ema>=0.8"),
    ("ema>=1.0", {}, "ema>=1.0"),
    ("ema>=1.5", {}, "ema>=1.5"),
    ("rvol_out_mid", {}, "rvol_out_mid"),
    ("adx<20", {}, "adx<20"),
    ("no_sunday", {}, "no_sunday"),
    ("no_weekend", {}, "no_weekend"),
    ("no_mon_sun", {}, "no_mon_sun"),
    ("long_only", {}, "long_only"),
    ("mom_side", {}, "mom_side"),
    ("hour_avoid_6_9", {}, "hour_avoid_6_9"),
    ("atr>=1.0%", {}, "atr>=1.0%"),
    ("partial25@3R", {"partial_at": 0.3, "partial_frac": 0.25}, None),
    ("partial33@4R", {"partial_at": 0.4, "partial_frac": 0.33}, None),
    ("be@3R", {"be_at": 0.3}, None),
    ("stop2.5ATR", {"atr_mult": 2.5}, None),
    ("rr=15", {"rr": 15.0}, None),
    ("ema1.0+no_sun", {}, ("ema>=1.0", "no_sunday")),
    ("ema1.0+rvol_out", {}, ("ema>=1.0", "rvol_out_mid")),
    ("ema1.0+longonly", {}, ("ema>=1.0", "long_only")),
]


def combo(*names):
    ks = [K(n) for n in names]
    return lambda side, i, f, hr, dw: all(k(side, i, f, hr, dw) for k in ks)


print(f"{'variant':<18}{'n':>5} {'WR':>6} {'testWR':>7} {'avgR':>7} {'testR':>7} "
      f"{'PF':>5} | {'full':>7} {'DD':>5} | {'May':>7} {'DD':>5} | "
      f"{'rollMed':>8} {'mDD':>5} {'wDD':>5} {'hit':>5} | {'hMed':>7} {'hMin':>7} {'hNeg':>5}")
print("-" * 150)
rows = []
for name, exit_over, keep in VARIANTS:
    kf = None
    if isinstance(keep, tuple):
        kf = combo(*keep)
    elif keep:
        kf = K(keep)
    r = run(exit_over, kf)
    rows.append((name, r))
    m, mt, pf, may = r["m"], r["mt"], r["pf"], r["may"]
    print(f"{name:<18}{m['n']:>5} {m['wr']:>5.1f}% {mt.get('wr',0):>6.1f}% "
          f"{m['avg_R']:>+7.3f} {mt.get('avg_R',0):>+7.3f} {m['pf']:>5.2f} | "
          f"{pf['ret_pct']:>+6.0f}% {pf['maxdd_pct']:>4.0f}% | "
          f"{may['ret_pct']:>+6.0f}% {may['maxdd_pct']:>4.0f}% | "
          f"{r['med']:>+7.1f}% {r['mdd']:>4.1f}% {r['wdd']:>4.1f}% {r['hits']:>2}/{r['nw']:<2} | "
          f"{r['hmed']:>+6.1f}% {r['hmin']:>+6.1f}% {r['hneg']:>2}/{len(cal_halves()):<2}", flush=True)

base = dict(rows)["baseline"]
print("\nWR up AND rolling median not down (potential free lunch):")
for name, r in rows:
    if name == "baseline":
        continue
    if r["m"]["wr"] > base["m"]["wr"] and r["med"] >= base["med"]:
        print(f"  {name}: WR {r['m']['wr']:.1f}% (base {base['m']['wr']:.1f}%), "
              f"rollMed {r['med']:+.1f}% (base {base['med']:+.1f}%), "
              f"full {r['pf']['ret_pct']:+.0f}% (base {base['pf']['ret_pct']:+.0f}%), "
              f"mDD {r['mdd']:.1f}% (base {base['mdd']:.1f}%)")
