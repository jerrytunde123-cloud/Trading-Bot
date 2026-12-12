"""Finalise the high-return variant: risk scaling, monthly path, concentration."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
PAIRS = F.available_pairs()
D = {s: F.load_pair(s, 120) for s in PAIRS}
Fd = {s: F.add_features(D[s], htf_min=240, htf_mode="cross",
                        htf_fast=20, htf_slow=50) for s in PAIRS}

BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_frac": 0.5,
        "be_at": 0.0, "vol_mult": 0.0, "fng": "none", "fee": 0.0006,
        "max_leverage": 3.0, "bk_look": 10, "trail_atr": 2.0,
        "timeout_bars": 84}

VARIANTS = {
    "A no-partial (aggressive)": {"partial_at": 0.0},
    "B partial@1R (balanced)": {"partial_at": 0.02},
    "C partial@2R": {"partial_at": 0.04},
}
end = max(d["ts"][-1] for d in D.values()) + 2 * 3_600_000

for name, ex in VARIANTS.items():
    p = dict(BASE)
    p.update(ex)
    cfg1 = B.make_cfg(p)
    trs = {}
    for s in PAIRS:
        p2 = dict(p)
        sig = F.strategy_signals("breakout", D[s], Fd[s], p2)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, cfg1))
    alltr = [t for _, tr in trs.values() for t in tr]
    a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
    b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
    A, T, W = (B.E.metrics(x, cfg1, 1) for x in (a, b, w))
    pos = sum(1 for _, tr in trs.values()
              if sum(t["R"] for t in tr if t["ts"] >= B.SPLIT_TS) > 0)
    print(f"\n=== {name}")
    print(f"  train {A['avg_R']:+.3f} | test {T['avg_R']:+.3f} PF {T.get('pf',0):.2f} "
          f"| window {W['avg_R']:+.3f} | pos {pos}/8 | hold {T['avg_bars']*2/24:.1f}d")
    for rf in (0.005, 0.0075, 0.01, 0.015, 0.02):
        c = B.make_cfg(dict(p, risk_frac=rf))
        pf = B.portfolio(trs, c, START, end, 3, 0.20, 1000.0)
        print(f"  risk {rf*100:>4.2f}%: ${pf['final']:>8.2f} {pf['ret_pct']:>+7.1f}% "
              f"dd={pf['maxdd_pct']:>4.1f}% n={pf['n']}")

# detail at chosen risk
for name, ex, rf in (("A no-partial", {"partial_at": 0.0}, 0.01),
                     ("B partial@1R", {"partial_at": 0.02}, 0.015)):
    p = dict(BASE)
    p.update(ex)
    c = B.make_cfg(dict(p, risk_frac=rf))
    trs = {}
    for s in PAIRS:
        sig = F.strategy_signals("breakout", D[s], Fd[s], p)
        d2 = dict(D[s])
        d2["_atr"] = Fd[s].atr
        d2["_atr2"] = Fd[s].atr
        trs[s] = (D[s], B.E.simulate(d2, sig, c))
    pf = B.portfolio(trs, c, START, end, 3, 0.20, 1000.0)
    print(f"\n--- {name} @ {rf*100:.1f}% risk")
    per = {}
    for _, s, t, pnl, eq in pf["realized"]:
        per.setdefault(s, [0, 0.0])
        per[s][0] += 1
        per[s][1] += pnl
    print("  per pair:", " ".join(f"{s.replace('USDT','')}:{v[0]}/{v[1]:+.0f}"
                                  for s, v in per.items()))
    monthly = {}
    for ts, s, t, pnl, eq in pf["realized"]:
        k = datetime.fromtimestamp(ts / 1000, timezone.utc).strftime("%Y-%m")
        monthly[k] = monthly.get(k, 0.0) + pnl
    eq = 1000.0
    line = []
    for k in sorted(monthly):
        eq += monthly[k]
        line.append(f"{k}:{monthly[k]:+.0f}/${eq:.0f}")
    print("  monthly:", " ".join(line))
    winR = sorted((t["R"] for _, tr in trs.values() for t in tr
                   if t["ts"] >= START), reverse=True)
    print(f"  window n={len(winR)} sumR={sum(winR):+.1f} "
          f"top5={sum(winR[:5]):+.1f}R "
          f"({100*sum(winR[:5])/sum(winR):.0f}% of R)" if winR else "")
