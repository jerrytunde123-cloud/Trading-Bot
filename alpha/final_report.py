"""Clean final numbers for the deployed 2h breakout profile (no trailing)."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
P = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
     "htf_slow": 50, "atr_mult": 2.0, "rr": 50.0, "partial_at": 0.0,
     "partial_frac": 0.5, "trail_atr": 0.0, "be_at": 0.0, "timeout_bars": 84,
     "fee": 0.0006, "bk_look": 10, "bk_buf": 0.0, "vol_mult": 0.0,
     "fng": "none", "risk_frac": 0.01, "max_leverage": 3.0}

PAIRS = F.available_pairs()
cfg = B.make_cfg(P)
trs = {}
for s in PAIRS:
    d, f, tr = B.run_pair(s, 120, "breakout", P)
    trs[s] = (d, tr)

alltr = [t for _, tr in trs.values() for t in tr]
a = [t for t in alltr if t["ts"] < B.SPLIT_TS]
b = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
w = [t for t in alltr if t["ts"] >= B.WINDOW_START]
A, T, W = (B.E.metrics(x, cfg, 1) for x in (a, b, w))
print(f"train n={A['n']} wr={A['wr']:.1f}% avgR={A['avg_R']:+.3f} PF={A['pf']:.2f}")
print(f"test  n={T['n']} wr={T['wr']:.1f}% avgR={T['avg_R']:+.3f} PF={T['pf']:.2f} "
      f"hold={T['avg_bars']*2/24:.1f}d")
print(f"recent n={W['n']} wr={W['wr']:.1f}% avgR={W['avg_R']:+.3f} PF={W['pf']:.2f}")

end = max(d["ts"][-1] for d, _ in trs.values()) + 2 * 3_600_000
pf = B.portfolio(trs, cfg, START, end, 3, 0.20, 1000.0)
print(f"\nMayDec ${pf['final']:.2f} {pf['ret_pct']:+.1f}% dd={pf['maxdd_pct']:.1f}% "
      f"n={pf['n']} skip={pf['skipped']} wr={pf['wr']:.1f}% avgR={pf['avgR']:+.3f}")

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
for k in sorted(monthly):
    eq += monthly[k]
    print(f"  {k}: {monthly[k]:+7.1f}  ${eq:7.0f}")

winR = sorted((t["R"] for _, tr in trs.values() for t in tr if t["ts"] >= START),
              reverse=True)
print(f"\nwindow R: n={len(winR)} sum={sum(winR):+.1f} top8={sum(winR[:8]):+.1f} "
      f"({100*sum(winR[:8])/sum(winR):.0f}% of R)")
print("top R:", [round(x, 2) for x in winR[:10]])
print("bottom R:", [round(x, 2) for x in winR[-5:]])
