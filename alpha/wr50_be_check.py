"""Check finalist sensitivity to break-even buffer / fees, aligned with paper."""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wr50_research as W

CANDS = {
    "baseline": {},
    "p10@0.5R T120": {"partial_at": 0.05, "partial_frac": 0.10, "timeout_bars": 120},
    "p10@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 96},
    "p10@0.75R T120": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
    "p10@1.0R T120": {"partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "p10@1.0R T96": {"partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 96},
    "s2.25 p10@1.0R T120": {"atr_mult": 2.25, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@1.0R T120": {"atr_mult": 2.5, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@1.0R T96": {"atr_mult": 2.5, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 96},
    "s2.75 p10@1.0R T120": {"atr_mult": 2.75, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s3.0 p10@1.0R T120": {"atr_mult": 3.0, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@0.75R T120": {"atr_mult": 2.5, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.75 p10@0.75R T120": {"atr_mult": 2.75, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
}

for buf in (0.0006, 0.0012):
    print(f"\n=== be_buffer={buf} ===")
    for name, over in CANDS.items():
        o = dict(over); o["be_buffer"] = buf
        r = W.ev(name, o)
        print(f"{name:<22} WR {r['wr']:5.1f} avgR {r['avgR']:+6.3f} PF {r['pf']:4.2f} "
              f"OOS {r['tWR']:5.1f}/{r['tR']:+6.3f} May {r['may']:+7.1f}% DD {r['dd']:4.1f}% n {r['n']}")
