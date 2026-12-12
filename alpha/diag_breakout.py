"""Audit the breakout + partial-at-1R + 2ATR trailing result.

Answers: is the May-Dec 2026 +117% broad-based, or a handful of lucky trades?
Also shows concentration, monthly path, and leverage/risk sensitivity.
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
P = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
     "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_at": 0.02,
     "partial_frac": 0.5, "trail_atr": 2.0, "timeout_bars": 168,
     "be_at": 0.0, "vol_mult": 0.0, "fng": "none", "risk_frac": 0.01,
     "fee": 0.0006, "bk_look": 20, "max_leverage": 3.0}
PAIRS = F.available_pairs()
cfg = B.make_cfg(P)

trs = {}
for s in PAIRS:
    d, f, tr = B.run_pair(s, 60, "breakout", P)
    trs[s] = (d, tr)
end = max(d["ts"][-1] for d, _ in trs.values()) + 3_600_000

# trades active in the window
win = []
for s, (d, tr) in trs.items():
    for t in tr:
        exit_ts = d["ts"][t["i_exit"]]
        if t["ts"] >= START and exit_ts < end:
            win.append((s, t, exit_ts))
win.sort(key=lambda x: x[1]["ts"])
Rs = sorted((t["R"] for _, t, _ in win), reverse=True)
print(f"window trades={len(win)} sumR={sum(Rs):+.1f} avgR={sum(Rs)/len(Rs):+.3f}")
print(f"wins={sum(1 for r in Rs if r>0)} WR={100*sum(1 for r in Rs if r>0)/len(Rs):.1f}%")
print(f"top R: {[round(r,2) for r in Rs[:8]]}")
print(f"top-8 contribution: {sum(Rs[:8]):+.1f}R of {sum(Rs):+.1f}R "
      f"({100*sum(Rs[:8])/sum(Rs):.0f}%)")
print(f"bottom R: {[round(r,2) for r in Rs[-5:]]}")

pf = B.portfolio(trs, cfg, START, end, 3, 0.20, 1000.0)
print(f"\nportfolio final=${pf['final']:.2f} ret={pf['ret_pct']:+.1f}% "
      f"dd={pf['maxdd_pct']:.1f}% n={pf['n']} skipped={pf['skipped']}")
per = {}
for _, s, t, pnl, eq in pf["realized"]:
    per.setdefault(s, [0, 0.0])
    per[s][0] += 1
    per[s][1] += pnl
print("per pair:", " ".join(f"{s.replace('USDT','')}:{v[0]}/{v[1]:+.0f}"
                            for s, v in per.items()))
monthly = {}
for ts, s, t, pnl, eq in pf["realized"]:
    k = datetime.fromtimestamp(ts / 1000, timezone.utc).strftime("%Y-%m")
    monthly[k] = monthly.get(k, 0.0) + pnl
eq = 1000.0
print("monthly:")
for k in sorted(monthly):
    eq += monthly[k]
    print(f"  {k}: {monthly[k]:+7.1f}  ${eq:7.0f}")

print("\nrisk / leverage sensitivity (same signals):")
for rf in (0.005, 0.01, 0.02, 0.03):
    for lev in (1.0, 3.0):
        c = B.make_cfg(dict(P, risk_frac=rf, max_leverage=lev))
        q = B.portfolio(trs, c, START, end, 3, 0.20, 1000.0)
        print(f"  risk {rf*100:.1f}% lev {lev:.0f}x: ${q['final']:8.2f} "
              f"{q['ret_pct']:+7.1f}% dd={q['maxdd_pct']:5.1f}% n={q['n']}")

# no brake, to see the true drawdown if the latch had fired
q = B.portfolio(trs, cfg, START, end, 3, None, 1000.0)
print(f"\nno brake: ${q['final']:.2f} {q['ret_pct']:+.1f}% dd={q['maxdd_pct']:.1f}%")
