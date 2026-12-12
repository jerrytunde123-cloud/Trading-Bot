"""Exit comparison AFTER fixing the trail_atr passthrough bug.

All variants use the 2h breakout (look 10) and 8 pairs. Reports:
  - out-of-sample avgR (2025+) and recent avgR (2025-07+)
  - May-Dec 2026 $1k portfolio (1% risk, 3 positions, 20% latch)
  - rolling 6-month median / hit-rate / drawdowns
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
        "htf_slow": 50, "atr_mult": 2.0, "partial_frac": 0.5, "be_at": 0.0,
        "vol_mult": 0.0, "fng": "none", "fee": 0.0006, "max_leverage": 3.0,
        "bk_look": 10, "bk_buf": 0.0, "risk_frac": 0.01, "timeout_bars": 84,
        "rr": 50.0, "partial_at": 0.0, "trail_atr": 0.0}

VARIANTS = {
    "fixed3 (old live)": {"rr": 3.0, "partial_at": 0.5, "timeout_bars": 18},
    "hold 84": {"rr": 50.0, "partial_at": 0.0, "timeout_bars": 84},
    "hold 84 p1R": {"rr": 50.0, "partial_at": 0.02, "timeout_bars": 84},
    "hold 84 p2R": {"rr": 50.0, "partial_at": 0.04, "timeout_bars": 84},
    "trail2": {"rr": 50.0, "partial_at": 0.0, "trail_atr": 2.0},
    "trail2 p1R": {"rr": 50.0, "partial_at": 0.02, "trail_atr": 2.0},
    "trail3": {"rr": 50.0, "partial_at": 0.0, "trail_atr": 3.0},
    "trail3 p1R": {"rr": 50.0, "partial_at": 0.02, "trail_atr": 3.0},
    "trail1.5 p1R": {"rr": 50.0, "partial_at": 0.02, "trail_atr": 1.5},
    "trail2 p1R t168": {"rr": 50.0, "partial_at": 0.02, "trail_atr": 2.0,
                        "timeout_bars": 168},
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


def build(over):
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
    return p, c, trs


def rolling(trs, risk=0.01, maxpos=3, brake=0.20):
    cfg = B.make_cfg(dict(BASE, risk_frac=risk))
    rets, dds, hits, ns = [], [], 0, []
    for t0 in starts():
        pf = B.portfolio(trs, cfg, t0, add_months(t0, 6), maxpos, brake, 1000.0)
        if pf["n"] == 0:
            continue
        rets.append(pf["ret_pct"])
        dds.append(pf["maxdd_pct"])
        ns.append(pf["n"])
        if pf["final"] >= 1500:
            hits += 1
    return (statistics.median(rets), min(rets), max(rets),
            statistics.median(dds), max(dds), hits, len(rets),
            statistics.median(ns))


print(f"{'variant':<18} | {'teR':>7} {'recR':>7} | {'MayDec':>7} {'DD':>5} "
      f"{'n':>4} | {'med6':>6} {'worst6':>7} | {'medDD':>5} {'wDD':>5} | "
      f"{'>=500':>7} | {'hold':>4}")
print("-" * 124)
for name, over in VARIANTS.items():
    p, c, trs = build(over)
    alltr = [t for _, tr in trs.values() for t in tr]
    te = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    rec = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    T = B.E.metrics(te, c, 1)
    R = B.E.metrics(rec, c, 1)
    end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
    pf = B.portfolio(trs, c, START, end, 3, 0.20, 1000.0)
    med, lo, hi, mdd, wdd, hits, nwin, nmed = rolling(trs)
    hold = T["avg_bars"] * 2 / 24 if T.get("n") else 0
    print(f"{name:<18} | {T['avg_R']:+7.3f} {R['avg_R']:+7.3f} | "
          f"{pf['ret_pct']:>+6.1f}% {pf['maxdd_pct']:>4.1f}% {pf['n']:>4} | "
          f"{med:>+5.1f}% {lo:>+6.1f}% | {mdd:>4.1f}% {wdd:>4.1f}% | "
          f"{hits:>3}/{nwin:<3} | {hold:>3.1f}d")
