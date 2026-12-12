"""Live-style backtest of the alpha bot for a $1,000 account.

Window: 2026-05-01 UTC -> latest available bar.
Sizing/risk exactly as trader.py: 1% risk per trade, max 3 positions,
3x leverage cap, 0.06%/side fees, 18-bar time stop, latched 20% DD brake.
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F

START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
START_EQ = 1000.0

P = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
     "htf_slow": 50, "atr_mult": 2.0, "rr": 3.0, "partial_at": 0.5,
     "partial_frac": 0.5, "timeout_bars": 18, "vol_mult": 0.0,
     "fng": "none", "risk_frac": 0.01, "fee": 0.0006, "ob_disp": 1.0,
     "ob_look": 4, "ob_max_age": 50, "ob_reject": True,
     "max_leverage": 3.0}

PAIRS = F.available_pairs()
cfg = B.make_cfg(P)

print("building trades ...")
trs = {}
last_ts = 0
for sym in PAIRS:
    d, f, tr = B.run_pair(sym, 60, "ob", P)
    trs[sym] = (d, tr)
    last_ts = max(last_ts, d["ts"][-1])

END = last_ts + 3_600_000
print(f"window {datetime.fromtimestamp(START/1000, timezone.utc):%Y-%m-%d} -> "
      f"{datetime.fromtimestamp(last_ts/1000, timezone.utc):%Y-%m-%d %H:%M} UTC")
print(f"pairs {len(PAIRS)}\n")


def report(label, pause_dd):
    pf = B.portfolio(trs, cfg, START, END, max_positions=3,
                     pause_dd=pause_dd, start=START_EQ)
    print(f"=== {label}")
    print(f"  start ${START_EQ:,.2f} -> final ${pf['final']:,.2f}")
    print(f"  YIELD: {pf['ret_pct']:+.2f}%   maxDD {pf['maxdd_pct']:.2f}%")
    print(f"  trades {pf['n']}  wins {pf['wins']}  WR {pf['wr']:.1f}%  "
          f"avgR {pf['avgR']:+.3f}  skipped {pf['skipped']}")
    # per-pair realized pnl
    per = {}
    for _, sym, t, pnl, eq in pf["realized"]:
        per.setdefault(sym, [0, 0.0])
        per[sym][0] += 1
        per[sym][1] += pnl
    print("  per pair (n / $): " + " ".join(
        f"{s.replace('USDT','')}:{v[0]}/{v[1]:+.0f}" for s, v in per.items()))
    # monthly equity
    monthly = {}
    for ts, sym, t, pnl, eq in pf["realized"]:
        key = datetime.fromtimestamp(ts / 1000, timezone.utc).strftime("%Y-%m")
        monthly[key] = monthly.get(key, 0.0) + pnl
    eq = START_EQ
    rows = []
    for k in sorted(monthly):
        eq += monthly[k]
        rows.append(f"{k}:{monthly[k]:+.1f} (${eq:.0f})")
    print("  monthly: " + " | ".join(rows))
    print()
    return pf


live = report("AS CONFIGURED — 20% latched drawdown brake", 0.20)
nobrake = report("NO drawdown brake (for comparison only)", None)
report("25% drawdown brake", 0.25)

# risk sensitivity (no brake, to isolate sizing effect)
for rf in (0.005, 0.02):
    c = B.make_cfg(dict(P, risk_frac=rf))
    pf = B.portfolio(trs, c, START, END, 3, None, START_EQ)
    print(f"risk {rf*100:.1f}%: final ${pf['final']:,.2f} "
          f"({pf['ret_pct']:+.2f}%) dd {pf['maxdd_pct']:.1f}% n={pf['n']}")
