"""Deep validation of >=50% win-rate exit candidates for the deployed breakout.

For each candidate: full/OOS/May-Dec WR & expectancy, fee stress, win quality,
disjoint calendar half-years, every rolling 6-month window, and per-pair OOS.
"""
import json, os, sys, statistics, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest as B, features as F, engine as E

HERE = os.path.dirname(os.path.abspath(__file__))
S = json.load(open(os.path.join(HERE, "settings.json")))
P0 = dict(S["strategy"]); RISK = S["risk_pct"]; MAXPOS = S.get("max_positions", 3)
SPLIT_TS = B.SPLIT_TS
START_TS = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)

DATA = {}
for sym in F.available_pairs():
    d = F.load_pair(sym, 120)
    f = F.add_features(d, htf_min=P0["htf"], htf_mode=P0["htf_mode"],
                       htf_fast=P0["htf_fast"], htf_slow=P0["htf_slow"])
    sig = F.strategy_signals("breakout", d, f, P0)
    d2 = dict(d); d2["_atr"] = f.atr; d2["_atr2"] = f.atr
    DATA[sym] = (d2, sig)
END_TS = max(d["ts"][-1] for d, _ in DATA.values()) + 2 * 3600000


def month_starts():
    out = []
    y, m = 2021, 1
    while (y, m) <= (2026, 7):
        out.append(int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def add_months(ts, n):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    y, m = d.year, d.month + n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


def half_windows():
    out = []
    for y in range(2021, 2027):
        out.append((f"{y} H1", int(datetime(y, 1, 1, tzinfo=timezone.utc).timestamp() * 1000),
                    int(datetime(y, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)))
        out.append((f"{y} H2", int(datetime(y, 7, 1, tzinfo=timezone.utc).timestamp() * 1000),
                    int(datetime(y + 1, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)))
    out[-1] = (out[-1][0], out[-1][1], END_TS)
    return out


CANDS = {
    "baseline 10R": {},
    "p10@0.5R": {"partial_at": 0.05, "partial_frac": 0.10},
    "p15@0.5R": {"partial_at": 0.05, "partial_frac": 0.15},
    "p20@0.5R": {"partial_at": 0.05, "partial_frac": 0.20},
    "p10@0.6R": {"partial_at": 0.06, "partial_frac": 0.10},
    "p15@0.6R": {"partial_at": 0.06, "partial_frac": 0.15},
    "p10@0.75R": {"partial_at": 0.075, "partial_frac": 0.10},
    "p12@0.75R": {"partial_at": 0.075, "partial_frac": 0.12},
    "p15@0.75R": {"partial_at": 0.075, "partial_frac": 0.15},
    "p20@0.75R": {"partial_at": 0.075, "partial_frac": 0.20},
    "p10@1.0R": {"partial_at": 0.10, "partial_frac": 0.10},
    "p15@1.0R": {"partial_at": 0.10, "partial_frac": 0.15},
    "p25@1.0R": {"partial_at": 0.10, "partial_frac": 0.25},
    "p10@0.5R T96": {"partial_at": 0.05, "partial_frac": 0.10, "timeout_bars": 96},
    "p10@0.5R T120": {"partial_at": 0.05, "partial_frac": 0.10, "timeout_bars": 120},
    "p15@0.5R T96": {"partial_at": 0.05, "partial_frac": 0.15, "timeout_bars": 96},
    "p10@0.75R T96": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 96},
    "p10@0.75R T120": {"partial_at": 0.075, "partial_frac": 0.10, "timeout_bars": 120},
    "p15@0.75R T120": {"partial_at": 0.075, "partial_frac": 0.15, "timeout_bars": 120},
    "p10@1.0R T120": {"partial_at": 0.10, "partial_frac": 0.10, "timeout_bars": 120},
}


def analyse(name, over, risk=RISK):
    p = dict(P0); p.update(over); p["risk_frac"] = risk
    cfg = B.make_cfg(p)
    trs, all_tr = {}, []
    for sym, (d2, sig) in DATA.items():
        tr = E.simulate(d2, sig, cfg)
        trs[sym] = (d2, tr); all_tr.extend(tr)
    all_tr.sort(key=lambda t: t["ts"])
    m = E.metrics(all_tr, cfg, 1)
    test = [t for t in all_tr if t["ts"] >= SPLIT_TS]
    mt = E.metrics(test, cfg, 1)
    ins = [t for t in all_tr if t["ts"] < SPLIT_TS]
    mi = E.metrics(ins, cfg, 1)
    rec = [t for t in all_tr if t["ts"] >= START_TS]
    mr = E.metrics(rec, cfg, 1)
    # fee-stressed WR/avgR
    def with_fee(trs_list, fee):
        out = []
        for t in trs_list:
            n = t["gross"] - 2 * fee
            out.append({**t, "net": n, "R": n / t["sl_dist_pct"]})
        return out
    f2 = E.metrics(with_fee(all_tr, 0.0012), cfg, 1)
    # win quality
    wins = [t for t in all_tr if t["net"] > 0]
    losses = [t for t in all_tr if t["net"] <= 0]
    tiny = sum(1 for t in wins if t["R"] < 0.10)
    avg_winR = statistics.mean(t["R"] for t in wins) if wins else 0
    avg_lossR = statistics.mean(t["R"] for t in losses) if losses else 0
    med_winR = statistics.median(t["R"] for t in wins) if wins else 0
    # May-Dec 2026 portfolio + write a fresh cfg with risk
    may = B.portfolio(trs, cfg, START_TS, END_TS, MAXPOS, None, 1000.0)
    # calendar halves
    halves = []
    for lab, t0, t1 in half_windows():
        q = B.portfolio(trs, cfg, t0, t1, MAXPOS, None, 1000.0)
        halves.append((lab, q["ret_pct"], q["maxdd_pct"]))
    hrets = [h[1] for h in halves]; hdds = [h[2] for h in halves]
    # rolling 6m windows
    rets, dds, hits = [], [], 0
    for t0 in month_starts():
        t1 = add_months(t0, 6)
        q = B.portfolio(trs, cfg, t0, t1, MAXPOS, None, 1000.0)
        rets.append(q["ret_pct"]); dds.append(q["maxdd_pct"])
        if q["final"] - 1000.0 >= 500.0:
            hits += 1
    # per pair OOS
    pair_pos = 0; pair_wr = []
    for sym, (d2, tr) in trs.items():
        te = [t for t in tr if t["ts"] >= SPLIT_TS]
        if te:
            mm = E.metrics(te, cfg, 1)
            if mm["avg_R"] > 0: pair_pos += 1
            pair_wr.append(mm["wr"])
    return {
        "name": name, "over": over, "risk": risk,
        "n": m["n"], "wr": m["wr"], "avgR": m["avg_R"], "pf": m["pf"],
        "isWR": mi["wr"], "isR": mi["avg_R"], "tWR": mt["wr"], "tR": mt["avg_R"],
        "rWR": mr["wr"], "rR": mr["avg_R"], "may": may["ret_pct"], "dd": may["maxdd_pct"],
        "f2WR": f2["wr"], "f2R": f2["avg_R"],
        "avg_winR": avg_winR, "avg_lossR": avg_lossR, "med_winR": med_winR,
        "tiny_win_pct": 100 * tiny / len(wins) if wins else 0,
        "halves_med": statistics.median(hrets), "halves_worst": min(hrets),
        "halves_neg": sum(1 for x in hrets if x < 0), "halves_medDD": statistics.median(hdds),
        "halves_worstDD": max(hdds),
        "roll_med": statistics.median(rets), "roll_worst": min(rets),
        "roll_medDD": statistics.median(dds), "roll_worstDD": max(dds),
        "roll_hits": hits, "roll_n": len(rets),
        "pair_pos": pair_pos, "pair_wr": statistics.mean(pair_wr) if pair_wr else 0,
        "halves": halves,
    }


def main():
    t0 = time.time()
    out = []
    for name, over in CANDS.items():
        r = analyse(name, over)
        out.append(r)
        print(f"{name:<16} WR {r['wr']:>5.1f} avgR {r['avgR']:>+6.3f} PF {r['pf']:>4.2f} | OOS {r['tWR']:>5.1f}/{r['tR']:>+.3f} "
              f"| f2WR {r['f2WR']:>5.1f} | May {r['may']:>+6.1f}% dd {r['dd']:>4.1f}% | halves med {r['halves_med']:>+6.1f}% worst {r['halves_worst']:>+6.1f}% neg {r['halves_neg']} "
              f"| roll med {r['roll_med']:>+6.1f}% >=500 {r['roll_hits']}/{r['roll_n']} wDD {r['roll_worstDD']:>4.1f}% | pairOOS {r['pair_pos']}/8", flush=True)
    json.dump(out, open(os.path.join(HERE, "wr50_validate.json"), "w"), indent=1)
    print(f"done in {time.time()-t0:.1f}s")

    base = out[0]
    print("\n=== DETAIL TABLE (sorted by full-sample WR) ===")
    print(f"{'candidate':<16} {'WR':>5} {'avgR':>6} {'PF':>4} {'IS WR':>5} {'IS R':>6} {'OOS WR':>6} {'OOS R':>6} {'f2 WR':>5} "
          f"{'May%':>6} {'DD%':>5} {'hMed%':>6} {'hWorst':>6} {'neg':>3} {'hDD':>4} {'rMed%':>6} {'>=500':>5} {'rWorst%':>7} {'rWDD':>4} {'pOOS':>4}")
    for r in sorted(out, key=lambda r: r["wr"], reverse=True):
        print(f"{r['name']:<16} {r['wr']:>5.1f} {r['avgR']:>+6.3f} {r['pf']:>4.2f} {r['isWR']:>5.1f} {r['isR']:>+6.3f} "
              f"{r['tWR']:>6.1f} {r['tR']:>+6.3f} {r['f2WR']:>5.1f} {r['may']:>+6.1f} {r['dd']:>5.1f} "
              f"{r['halves_med']:>+6.1f} {r['halves_worst']:>+6.1f} {r['halves_neg']:>3} {r['halves_worstDD']:>4.1f} "
              f"{r['roll_med']:>+6.1f} {r['roll_hits']:>2}/{r['roll_n']:<2} {r['roll_worst']:>+6.1f} {r['roll_worstDD']:>4.1f} {r['pair_pos']:>2}/8")

    print("\n=== WIN QUALITY ===")
    for r in sorted(out, key=lambda r: r["wr"], reverse=True):
        print(f"{r['name']:<16} avgWinR {r['avg_winR']:>+5.2f} medWinR {r['med_winR']:>+5.2f} avgLossR {r['avg_lossR']:>+5.2f} "
              f"tinyWins(<0.1R) {r['tiny_win_pct']:>5.1f}%")

    print("\n=== HALF-YEAR RETURNS (1.5% risk) ===")
    labs = [h[0] for h in out[0]["halves"]]
    print(f"{'candidate':<16} " + " ".join(f"{l:>7}" for l in labs))
    for r in sorted(out, key=lambda r: r["wr"], reverse=True):
        print(f"{r['name']:<16} " + " ".join(f"{h[1]:>+6.1f}%" for h in r["halves"]))


if __name__ == "__main__":
    main()
