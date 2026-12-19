"""Validation of top candidates: per-pair, per-half, per-side, OOS, and
EMA-threshold sensitivity. Research only; production untouched.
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
DAS = min(d["ts"][0] for d in D.values())


def ema_d(f, i):
    if not f.ema_trend[i] or not f.atr[i]:
        return None
    return (f.close[i] - f.ema_trend[i]) / f.atr[i]


def make_keep(ema_th=None, no_sun=False, no_mon=False, no_sat=False, rvol_out=False):
    def fn(side, i, f, hr, dw):
        if ema_th is not None:
            e = ema_d(f, i)
            if e is None or abs(e) < ema_th:
                return False
        if no_sun and dw == 6:
            return False
        if no_mon and dw == 0:
            return False
        if no_sat and dw == 5:
            return False
        if rvol_out and not (f.rvol[i] < 0.8 or f.rvol[i] >= 1.5):
            return False
        return True
    return fn


def build(keep, exit_over=None):
    p = dict(BASE); p.update(exit_over or {})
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
    return trs, cfg


def add_months(ts, n):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    y, m = d.year, d.month + n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


def starts():
    out = []
    for y in range(2021, 2027):
        for m in range(1, 13):
            if (y, m) > (2026, 7):
                return out
            out.append(int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000))


def cal_halves():
    out = []
    for y in range(2021, 2027):
        out.append((f"{y}H1", int(datetime(y, 1, 1, tzinfo=timezone.utc).timestamp() * 1000),
                    int(datetime(y, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)))
        out.append((f"{y}H2", int(datetime(y, 7, 1, tzinfo=timezone.utc).timestamp() * 1000),
                    int(datetime(y + 1, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)))
    return out


def portfolio_stats(trs, cfg):
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    may = B.portfolio(trs, cfg, START, end, 3, None, 1000.0)
    rets, dds, hits = [], [], 0
    for t0 in starts():
        q = B.portfolio(trs, cfg, t0, add_months(t0, 6), 3, None, 1000.0)
        if q["n"]:
            rets.append(q["ret_pct"]); dds.append(q["maxdd_pct"])
            if q["final"] >= 1500: hits += 1
    return {"may": may, "med": statistics.median(rets), "mdd": statistics.median(dds),
            "wdd": max(dds), "hits": hits, "n": len(rets)}


CAND = {
    "baseline": make_keep(),
    "ema1.0+no_sun": make_keep(1.0, no_sun=True),
    "ema1.0+no_mon_sun": make_keep(1.0, no_sun=True, no_mon=True),
    "ema1.0+no_monday": make_keep(1.0, no_mon=True),
    "ema1.0+no_weekend": make_keep(1.0, no_sun=True, no_sat=True),
    "ema1.0+no_mon_sun+rvol": make_keep(1.0, no_sun=True, no_mon=True, rvol_out=True),
    "rvol_out+no_sun": make_keep(no_sun=True, rvol_out=True),
}

print("=== HEADLINE (1.5% risk, 3 pos) ===")
print(f"{'variant':<24}{'WR':>6} {'testWR':>7} {'avgR':>7} {'testR':>7} | {'May':>7} {'DD':>5} | "
      f"{'rollMed':>8} {'mDD':>5} {'wDD':>5} {'hit':>5}")
store = {}
for name, keep in CAND.items():
    trs, cfg = build(keep)
    alltr = [t for _, tr in trs.values() for t in tr]
    te = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    m = B.E.metrics(alltr, cfg, 1); mt = B.E.metrics(te, cfg, 1)
    ps = portfolio_stats(trs, cfg)
    store[name] = (trs, cfg, alltr, m, mt, ps)
    print(f"{name:<24}{m['wr']:>5.1f}% {mt['wr']:>6.1f}% {m['avg_R']:>+7.3f} {mt['avg_R']:>+7.3f} | "
          f"{ps['may']['ret_pct']:>+6.0f}% {ps['may']['maxdd_pct']:>4.0f}% | "
          f"{ps['med']:>+7.1f}% {ps['mdd']:>4.1f}% {ps['wdd']:>4.1f}% {ps['hits']:>2}/{ps['n']}")

print("\n=== per-pair WR / avgR (test period) : baseline vs ema1.0+no_mon_sun ===")
b_tr = store["baseline"][2]; c_tr = store["ema1.0+no_mon_sun"][2]
for s in PAIRS:
    def pair_tr(trs, sym):
        return [t for t in trs[sym][1] if t["ts"] >= B.SPLIT_TS]
    xb = pair_tr(store["baseline"][0], s); xc = pair_tr(store["ema1.0+no_mon_sun"][0], s)
    wb = 100 * sum(1 for t in xb if t["R"] > 0) / len(xb) if xb else 0
    wc = 100 * sum(1 for t in xc if t["R"] > 0) / len(xc) if xc else 0
    ab = sum(t["R"] for t in xb) / len(xb) if xb else 0
    ac = sum(t["R"] for t in xc) / len(xc) if xc else 0
    print(f"  {s:<10} base WR {wb:5.1f}% avgR {ab:+.3f} (n{xb.__len__():>3}) | "
          f"cand WR {wc:5.1f}% avgR {ac:+.3f} (n{len(xc):>3})")

print("\n=== calendar halves: baseline vs ema1.0+no_mon_sun (ret %, fresh $1k) ===")
for label, t0, t1 in cal_halves():
    rb = B.portfolio(store["baseline"][0], store["baseline"][1], t0, t1, 3, None, 1000.0)
    rc = B.portfolio(store["ema1.0+no_mon_sun"][0], store["ema1.0+no_mon_sun"][1],
                     t0, t1, 3, None, 1000.0)
    print(f"  {label}: base {rb['ret_pct']:+7.1f}% (dd {rb['maxdd_pct']:4.1f}%) | "
          f"cand {rc['ret_pct']:+7.1f}% (dd {rc['maxdd_pct']:4.1f}%)")

print("\n=== EMA threshold sensitivity (with no_sun / no_mon_sun) ===")
print(f"{'ema':>5} | {'no_sun WR':>9} {'rollMed':>8} {'calMin':>7} | {'no_mon_sun WR':>13} {'rollMed':>8} {'calMin':>7}")
for th in (0.6, 0.8, 0.9, 1.0, 1.1, 1.2, 1.5):
    out = []
    for mon in (False, True):
        keep = make_keep(th, no_sun=True, no_mon=mon)
        trs, cfg = build(keep)
        alltr = [t for _, tr in trs.values() for t in tr]
        wr = 100 * sum(1 for t in alltr if t["R"] > 0) / len(alltr)
        rets = []
        for t0 in starts():
            q = B.portfolio(trs, cfg, t0, add_months(t0, 6), 3, None, 1000.0)
            if q["n"]: rets.append(q["ret_pct"])
        hs = []
        for _, t0, t1 in cal_halves():
            q = B.portfolio(trs, cfg, t0, t1, 3, None, 1000.0)
            if q["n"]: hs.append(q["ret_pct"])
        out.append((wr, statistics.median(rets), min(hs)))
    a, b = out
    print(f"{th:>5.1f} | {a[0]:>8.1f}% {a[1]:>+7.1f}% {a[2]:>+6.1f}% | "
          f"{b[0]:>12.1f}% {b[1]:>+7.1f}% {b[2]:>+6.1f}%")
