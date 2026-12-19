"""Extended validation for win-rate finalists, aligned with paper BE buffer."""
import json, os, sys, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wr50_validate as V

BE = 0.0012
CANDS = {
    "baseline": {},
    "p10@0.5R T120": {"partial_at": 0.05, "partial_frac": 0.10, "timeout_bars": 120},
    "p10@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 96},
    "p10@0.75R T120": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
    "p15@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.15, "timeout_bars": 96},
    "p15@0.75R T120": {"partial_at": 0.075, "partial_frac": 0.15, "timeout_bars": 120},
    "p10@1.0R T120": {"partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "p15@1.0R T120": {"partial_at": 0.10, "partial_frac": 0.15, "timeout_bars": 120},
    "s2.25 p10@1.0R T120": {"atr_mult": 2.25, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@1.0R T120": {"atr_mult": 2.5, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@1.0R T96": {"atr_mult": 2.5, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 96},
    "s2.75 p10@1.0R T120": {"atr_mult": 2.75, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s3.0 p10@1.0R T120": {"atr_mult": 3.0, "partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.5 p10@0.75R T96": {"atr_mult": 2.5, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 96},
    "s2.5 p10@0.75R T120": {"atr_mult": 2.5, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
    "s2.75 p10@0.75R T120": {"atr_mult": 2.75, "partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
}

out = []
for name, over in CANDS.items():
    o = dict(over)
    if o: o["be_buffer"] = BE
    r = V.analyse(name, o)
    out.append(r)
    print(f"{name:<24} WR {r['wr']:5.1f} avgR {r['avgR']:+6.3f} PF {r['pf']:4.2f} "
          f"OOS {r['tWR']:5.1f}/{r['tR']:+6.3f} f2WR {r['f2WR']:5.1f} "
          f"May {r['may']:+7.1f}% DD {r['dd']:4.1f}% | halves med {r['halves_med']:+6.1f} "
          f"worst {r['halves_worst']:+6.1f} neg {r['halves_neg']} | roll med {r['roll_med']:+6.1f} "
          f">=500 {r['roll_hits']}/{r['roll_n']} worst {r['roll_worst']:+6.1f} DD {r['roll_worstDD']:4.1f} "
          f"| pOOS {r['pair_pos']}/8", flush=True)
json.dump(out, open(os.path.join(V.HERE, "wr50_validate2.json"), "w"), indent=1)
print("\n=== HALF-YEAR RETURNS (1.5%) ===")
labs = [h[0] for h in out[0]["halves"]]
print(f"{'candidate':<24} " + " ".join(f"{l:>7}" for l in labs))
for r in out:
    print(f"{r['name']:<24} " + " ".join(f"{h[1]:>+6.1f}%" for h in r["halves"]))
print("\n=== WIN QUALITY ===")
for r in out:
    print(f"{r['name']:<24} avgWinR {r['avg_winR']:+5.2f} medWinR {r['med_winR']:+5.2f} "
          f"avgLossR {r['avg_lossR']:+5.2f} tinyWins {r['tiny_win_pct']:5.1f}%")
