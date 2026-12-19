"""1.5% vs 2.5% risk profile backtest for win-rate finalists (May-Dec 2026)."""
import json, os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wr50_research as W
import backtest as B
import engine as E
import features as F

CANDS = {
    "baseline": {},
    "p10@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 96},
    "p15@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.15, "timeout_bars": 96},
    "p10@1.0R T120": {"partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@1.0R T120": {"atr_mult": 2.5, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@0.75R T96": {"atr_mult": 2.5, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 96},
    "s2.75 p10@1.0R T120": {"atr_mult": 2.75, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.75 p10@0.75R T120": {"atr_mult": 2.75, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
}

rows = []
for name, over in CANDS.items():
    rec = {"name": name}
    for risk in (0.015, 0.025):
        o = dict(over)
        if o:
            o["be_buffer"] = 0.0012
        r = W.ev(f"{name}@{risk}", o, risk=risk)
        rec[f"r{int(risk*1000)}"] = r
    rows.append(rec)

print(f"{'candidate':<24} {'WR':>5} {'avgR':>6} {'PF':>4} | "
      f"{'1.5% final':>11} {'ret%':>8} {'DD%':>5} | {'2.5% final':>11} {'ret%':>8} {'DD%':>5} {'n':>5}")
for rec in rows:
    a, b = rec["r15"], rec["r25"]
    print(f"{rec['name']:<24} {a['wr']:>5.1f} {a['avgR']:>+6.3f} {a['pf']:>4.2f} | "
          f"{1000*(1+a['may']/100):>11.2f} {a['may']:>+8.1f} {a['dd']:>5.1f} | "
          f"{1000*(1+b['may']/100):>11.2f} {b['may']:>+8.1f} {b['dd']:>5.1f} {a['n']:>5}")
json.dump(rows, open(os.path.join(W.HERE, "wr50_profiles.json"), "w"), indent=1)
