"""Calendar half-year backtest (Jan-Jun / Jul-Dec) for win-rate finalists.

Uses bot_work/data_ext (2020 data prepended to the 2021-2026 CSVs) so the
2020 halves can be tested for the pairs that existed then. Each window starts
fresh at $1,000; both 1.5% and 2.5% risk are reported.
"""
import json, os, sys, statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import backtest as B
import features as F
import engine as E

F.DATA_DIR = os.path.join(HOME, "bot_work", "data_ext")
S = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "settings.json")))
P0 = dict(S["strategy"])
MAXPOS = S.get("max_positions", 3)

CANDS = {
    "baseline": {},
    "p10@0.5R T120": {"partial_at": 0.05, "partial_frac": 0.10,
                      "timeout_bars": 120},
    "p10@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.10,
                      "timeout_bars": 96},
    "p15@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.15,
                      "timeout_bars": 96},
    "p10@1.0R T120": {"partial_at": 0.10, "partial_frac": 0.10,
                      "timeout_bars": 120},
    "s2.5 p10@0.75R T96": {"atr_mult": 2.5, "partial_at": 0.075,
                           "partial_frac": 0.10, "timeout_bars": 96},
    "s2.5 p10@1.0R T120": {"atr_mult": 2.5, "partial_at": 0.10,
                           "partial_frac": 0.10, "timeout_bars": 120},
    "s2.75 p10@0.75R T120": {"atr_mult": 2.75, "partial_at": 0.075,
                             "partial_frac": 0.10, "timeout_bars": 120},
}

PAIRS = F.available_pairs()
DATA = {}
for sym in PAIRS:
    d = F.load_pair(sym, 120)
    f = F.add_features(d, htf_min=P0["htf"], htf_mode=P0["htf_mode"],
                       htf_fast=P0["htf_fast"], htf_slow=P0["htf_slow"])
    sig = F.strategy_signals("breakout", d, f, P0)
    d2 = dict(d)
    d2["_atr"] = f.atr
    d2["_atr2"] = f.atr
    DATA[sym] = (d2, sig)
    print(f"{sym}: {len(d['ts'])} bars, first="
          f"{datetime.fromtimestamp(d['ts'][0]/1000, timezone.utc):%Y-%m-%d}",
          flush=True)
END_TS = max(d["ts"][-1] for d, _ in DATA.values()) + 2 * 3600000
print("data end", datetime.fromtimestamp(END_TS / 1000, timezone.utc),
      flush=True)


def half_windows():
    out = []
    for y in range(2020, 2027):
        for half, (m0, m1) in enumerate(((1, 7), (7, 13)), start=1):
            t0 = int(datetime(y, m0, 1, tzinfo=timezone.utc).timestamp() * 1000)
            if m1 == 13:
                t1 = int(datetime(y + 1, 1, 1,
                                  tzinfo=timezone.utc).timestamp() * 1000)
            else:
                t1 = int(datetime(y, m1, 1,
                                  tzinfo=timezone.utc).timestamp() * 1000)
            if t0 >= END_TS:
                continue
            t1 = min(t1, END_TS)
            label = f"{y} H{half}"
            if y == 2026 and half == 2:
                label += "*"
            out.append((label, t0, t1))
    return out


HALVES = half_windows()
print("windows:", [h[0] for h in HALVES], flush=True)


def run_candidate(over, risk):
    p = dict(P0)
    p.update(over)
    p["risk_frac"] = risk
    p["be_buffer"] = 0.0012
    cfg = B.make_cfg(p)
    trs = {}
    all_tr = []
    for sym, (d2, sig) in DATA.items():
        tr = E.simulate(d2, sig, cfg)
        trs[sym] = (d2, tr)
        all_tr.extend(tr)
    m = E.metrics(all_tr, cfg, 1)
    res = {"wr": m["wr"], "avgR": m["avg_R"], "pf": m["pf"], "n": m["n"],
           "halves": []}
    for lab, t0, t1 in HALVES:
        q = B.portfolio(trs, cfg, t0, t1, MAXPOS, None, 1000.0)
        res["halves"].append({"label": lab, "ret": q["ret_pct"],
                              "dd": q["maxdd_pct"], "n": q["n"],
                              "wr": q["wr"], "final": q["final"]})
    return res


out = {}
for name, over in CANDS.items():
    out[name] = {}
    for risk in (0.015, 0.025):
        out[name][f"{risk:.3f}"] = run_candidate(over, risk)
        print("done", name, risk, flush=True)

json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "wr50_halves_all.json"), "w"), indent=1)
labels = [h[0] for h in HALVES]

for risk_key, risk_pct in (("0.015", "1.5%"), ("0.025", "2.5%")):
    print(f"\n=== {risk_pct} RISK — return by calendar half-year (start $1,000) ===")
    print(f"{'candidate':<24} " + " ".join(f"{l:>9}" for l in labels))
    for name in CANDS:
        r = out[name][risk_key]
        print(f"{name:<24} " + " ".join(f"{h['ret']:>+8.1f}%" for h in r["halves"]))
    print(f"\n=== {risk_pct} RISK — summary ===")
    base = out["baseline"][risk_key]["halves"]
    print(f"{'candidate':<24} {'median':>8} {'mean':>8} {'worst':>8} {'worstDD':>8} "
          f"{'+halves':>8} {'-halves':>8} {'beatBase':>9} {'avgDiff':>9}")
    for name in CANDS:
        r = out[name][risk_key]
        rets = [h["ret"] for h in r["halves"]]
        dds = [h["dd"] for h in r["halves"]]
        diffs = [h["ret"] - b["ret"] for h, b in zip(r["halves"], base)]
        print(f"{name:<24} {statistics.median(rets):>+7.1f}% "
              f"{statistics.mean(rets):>+7.1f}% {min(rets):>+7.1f}% "
              f"{max(dds):>7.1f}% {sum(1 for x in rets if x > 0):>8} "
              f"{sum(1 for x in rets if x < 0):>8} "
              f"{sum(1 for x in diffs if x > 0):>5}/{len(diffs):<3} "
              f"{statistics.mean(diffs):>+8.1f}%")
    print(f"\n=== {risk_pct} RISK — drawdown by half-year ===")
    print(f"{'candidate':<24} " + " ".join(f"{l:>9}" for l in labels))
    for name in CANDS:
        r = out[name][risk_key]
        print(f"{name:<24} " + " ".join(f"{h['dd']:>8.1f}%" for h in r["halves"]))
    print()
