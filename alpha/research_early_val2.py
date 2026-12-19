"""Fixed-portfolio validation of early-exit candidates across broad history.

Uses a corrected portfolio event order: when a trade's entry and exit share
the same bar timestamp, its entry is processed before its exit (the existing
backtest.portfolio sorts exits before entries, dropping same-bar SL losses).
"""
import os, sys, json, statistics, time
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R

R.load()
RAW = R.RAW
SIGS = R.SIGS
P0 = R.CFG0
SPLIT = B.SPLIT_TS
START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
END_TS = max(r["d2"]["ts"][-1] for r in RAW.values()) + 2 * 3600000
BAR_MS = 2 * 3600000


def add_months(ts, n):
    d = datetime.fromtimestamp(ts / 1000, timezone.utc)
    y, m = d.year, d.month + n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)


def half_windows():
    out = []
    for y in range(2020, 2027):
        for half, (m0, m1) in enumerate(((1, 7), (7, 13)), start=1):
            t0 = int(datetime(y, m0, 1, tzinfo=timezone.utc).timestamp() * 1000)
            t1 = (int(datetime(y + 1, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
                  if m1 == 13 else int(datetime(y, m1, 1, tzinfo=timezone.utc).timestamp() * 1000))
            if t0 >= END_TS:
                continue
            t1 = min(t1, END_TS)
            out.append((f"{y} H{half}" + ("*" if y == 2026 and half == 2 else ""), t0, t1))
    return out


def month_starts(y0=2020, m0=7, y1=2026, m1=7):
    out = []
    y, m = y0, m0
    while (y, m) <= (y1, m1):
        out.append((y, m))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    out_out = []
    # include only windows whose start is before END_TS
    for y, m in out:
        ts = int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)
        if ts < END_TS:
            out_out.append(ts)
    return out_out


HALVES = half_windows()
ROLLS = month_starts()


def portfolio_fixed(trades_by_pair, cfg, t0_ts, t1_ts, max_positions=3,
                    pause_dd=None, start=1000.0):
    events = []
    for sym, (d, tr) in trades_by_pair.items():
        for idx, t in enumerate(tr):
            entry_ts = t["ts"]
            exit_ts = d["ts"][t["i_exit"]]
            if entry_ts < t0_ts or exit_ts >= t1_ts:
                continue
            same = entry_ts == exit_ts
            events.append((entry_ts, 1, sym, idx, t, exit_ts, same, True))
            events.append((exit_ts, 2 if same else 0, sym, idx, t, exit_ts, same, False))
    events.sort(key=lambda x: (x[0], x[1]))
    eq = start
    peak = eq
    mdd = 0.0
    open_pos = {}
    realized = []
    skipped = 0
    for when, kind, sym, idx, t, exit_ts, same, is_entry in events:
        if not is_entry:
            if sym not in open_pos:
                continue
            idx0, notional = open_pos.pop(sym)
            if idx0 != idx:
                continue
            pnl = notional * t["net"]
            eq += pnl
            peak = max(peak, eq)
            mdd = max(mdd, (peak - eq) / peak)
            realized.append((exit_ts, sym, t, pnl, eq))
        else:
            if pause_dd is not None and (peak - eq) / peak >= pause_dd:
                skipped += 1
                continue
            if sym in open_pos or len(open_pos) >= max_positions:
                skipped += 1
                continue
            notional = min(eq * cfg.risk_frac / t["sl_dist_pct"],
                           eq * cfg.max_leverage)
            open_pos[sym] = (idx, notional)
    n = len(realized)
    wins = sum(1 for x in realized if x[3] > 0)
    avg_r = sum(x[2]["R"] for x in realized) / n if n else 0.0
    return {"n": n, "skipped": skipped, "wins": wins,
            "wr": 100 * wins / n if n else 0.0,
            "avgR": avg_r, "final": eq,
            "ret_pct": (eq / start - 1) * 100, "maxdd_pct": mdd * 100,
            "realized": realized}


def simulate_all(over, fee=None):
    p = dict(P0)
    p.update(over)
    if fee is not None:
        p["fee"] = fee
    cfg = B.make_cfg(p)
    trs, alltr = {}, []
    for sym, r in RAW.items():
        tr = R.simulate_ext(r["d2"], SIGS[sym], p)
        trs[sym] = (r["d2"], tr)
        alltr.extend(tr)
    return cfg, trs, alltr


def summarize_trades(alltr, cfg):
    m = E.metrics(alltr, cfg, 1)
    ins = [t for t in alltr if t["ts"] < SPLIT]
    oos = [t for t in alltr if t["ts"] >= SPLIT]
    mi = E.metrics(ins, cfg, 1)
    mo = E.metrics(oos, cfg, 1)
    return {"n": m["n"], "wr": m["wr"], "avgR": m["avg_R"], "pf": m["pf"],
            "sumR": m["avg_R"] * m["n"],
            "is_n": mi["n"], "is_wr": mi["wr"], "is_R": mi["avg_R"],
            "is_sumR": mi["avg_R"] * mi["n"],
            "oos_n": mo["n"], "oos_wr": mo["wr"], "oos_R": mo["avg_R"],
            "oos_sumR": mo["avg_R"] * mo["n"],
            "reasons": {k: sum(1 for t in alltr if t["reason"] == k)
                        for k in ("SL", "TP", "TIME", "EARLY", "BE", "LOCK", "TRAIL", "EOD")}}


def portfolio_stats(trs, cfg, risk):
    cfg.risk_frac = risk
    may = portfolio_fixed(trs, cfg, START, END_TS, 3, None, 1000.0)
    rolls = []
    for t0 in ROLLS:
        q = portfolio_fixed(trs, cfg, t0, add_months(t0, 6), 3, None, 1000.0)
        if q["n"]:
            rolls.append(q)
    rrets = [q["ret_pct"] for q in rolls]
    rdds = [q["maxdd_pct"] for q in rolls]
    rwrs = [q["wr"] for q in rolls]
    halves = []
    for lab, t0, t1 in HALVES:
        q = portfolio_fixed(trs, cfg, t0, t1, 3, None, 1000.0)
        if q["n"]:
            halves.append({"label": lab, "n": q["n"], "wr": q["wr"],
                           "ret": q["ret_pct"], "dd": q["maxdd_pct"],
                           "final": q["final"], "skipped": q["skipped"]})
    hrets = [h["ret"] for h in halves]
    full = portfolio_fixed(trs, cfg,
                           min(r["d2"]["ts"][0] for r in RAW.values()),
                           END_TS, 3, None, 1000.0)
    return {
        "may_n": may["n"], "may_wr": may["wr"], "may_ret": may["ret_pct"],
        "may_dd": may["maxdd_pct"],
        "roll_med": statistics.median(rrets) if rrets else 0.0,
        "roll_mean": statistics.mean(rrets) if rrets else 0.0,
        "roll_min": min(rrets) if rrets else 0.0,
        "roll_wdd": max(rdds) if rdds else 0.0,
        "roll_wr_med": statistics.median(rwrs) if rwrs else 0.0,
        "roll_hits": sum(1 for x in rrets if x >= 50.0),
        "roll_pos": sum(1 for x in rrets if x > 0),
        "roll_n": len(rrets),
        "half_med": statistics.median(hrets) if hrets else 0.0,
        "half_min": min(hrets) if hrets else 0.0,
        "half_neg": sum(1 for x in hrets if x < 0),
        "half_wdd": max(h["dd"] for h in halves) if halves else 0.0,
        "half_wr_med": statistics.median([h["wr"] for h in halves]) if halves else 0.0,
        "halves": halves,
        "full_n": full["n"], "full_wr": full["wr"], "full_ret": full["ret_pct"],
        "full_dd": full["maxdd_pct"], "full_skipped": full["skipped"],
    }


def main():
    CANDS = {
        "baseline": {},
        "mfe<1.0@48b": {"early_exit_bars": 48, "early_exit_if_mfe_below": 1.0},
        "mfe<2.0@36b": {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0},
        "mfe<2.0@42b": {"early_exit_bars": 42, "early_exit_if_mfe_below": 2.0},
        "mfe<2.0@48b": {"early_exit_bars": 48, "early_exit_if_mfe_below": 2.0},
        "mfe<2.0@54b": {"early_exit_bars": 54, "early_exit_if_mfe_below": 2.0},
        "mfe<1.5@36b": {"early_exit_bars": 36, "early_exit_if_mfe_below": 1.5},
        "mfe<1.5@42b": {"early_exit_bars": 42, "early_exit_if_mfe_below": 1.5},
        "mfe<1.5@48b": {"early_exit_bars": 48, "early_exit_if_mfe_below": 1.5},
        "mfe<2.5@36b": {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.5},
        "mfe<2.5@42b": {"early_exit_bars": 42, "early_exit_if_mfe_below": 2.5},
        "cur<0.25@48b": {"early_exit_bars": 48, "early_exit_if_cur_below": 0.25},
        "mfe<2.0&cur<0.5@48b": {"early_exit_bars": 48, "early_exit_if_mfe_below": 2.0,
                                "early_exit_if_cur_below": 0.5},
        "mfe<2.5&cur<0.5@48b": {"early_exit_bars": 48, "early_exit_if_mfe_below": 2.5,
                                "early_exit_if_cur_below": 0.5},
        "mfe<2.5&cur<0.25@48b": {"early_exit_bars": 48, "early_exit_if_mfe_below": 2.5,
                                 "early_exit_if_cur_below": 0.25},
        "mfe<1.5&cur<0.5@36b": {"early_exit_bars": 36, "early_exit_if_mfe_below": 1.5,
                                "early_exit_if_cur_below": 0.5},
    }

    out = {}
    for idx, (name, over) in enumerate(CANDS.items(), 1):
        t0 = time.time()
        cfg, trs, alltr = simulate_all(over)
        r = {"name": name, "over": over, "trades": summarize_trades(alltr, cfg)}
        for risk in (0.015, 0.025):
            r[f"r{int(risk*1000)}"] = portfolio_stats(trs, cfg, risk)
        # fee stress x2: trade metrics + May-Dec 1.5%
        cfg2, trs2, alltr2 = simulate_all(over, fee=0.0012)
        r["fee2"] = summarize_trades(alltr2, cfg2)
        cfg2.risk_frac = 0.015
        r["fee2"]["may_ret15"] = portfolio_fixed(trs2, cfg2, START, END_TS, 3, None, 1000.0)["ret_pct"]
        out[name] = r
        t = r["trades"]; p15 = r["r15"]; p25 = r["r25"]
        print(f"[{idx}/{len(CANDS)}] {name:<24} {time.time()-t0:4.1f}s | n={t['n']:>4} WR={t['wr']:>5.1f}% "
              f"avgR={t['avgR']:>+6.3f} sumR={t['sumR']:>+5.0f} OOS {t['oos_n']:>4}/{t['oos_wr']:>5.1f}%/{t['oos_R']:>+6.3f}/{t['oos_sumR']:>+4.0f} | "
              f"May15 {p15['may_ret']:>+6.1f}% dd{p15['may_dd']:>4.1f} wr{p15['may_wr']:>4.1f} | "
              f"May25 {p25['may_ret']:>+6.1f}% dd{p25['may_dd']:>4.1f} | "
              f"rMed15 {p15['roll_med']:>+5.0f}% rMin15 {p15['roll_min']:>+5.0f}% "
              f"hMed15 {p15['half_med']:>+5.0f}% hMin15 {p15['half_min']:>+5.0f}%", flush=True)

    json.dump(out, open(os.path.join(HERE, "research_early_val2.json"), "w"), indent=1)

    print("\n=== TRADE-LEVEL ===")
    print(f"{'candidate':<24}{'n':>5}{'WR':>7}{'avgR':>8}{'PF':>6}{'sumR':>7} | {'OOS_wr':>7}{'OOS_R':>8}{'OOS_sum':>8} | {'fee2WR':>7}{'fee2R':>8}{'fee2May':>8}")
    for name, r in out.items():
        t = r["trades"]; f = r["fee2"]
        print(f"{name:<24}{t['n']:>5}{t['wr']:>6.1f}%{t['avgR']:>+8.3f}{t['pf']:>6.2f}{t['sumR']:>+7.0f} | "
              f"{t['oos_wr']:>6.1f}%{t['oos_R']:>+8.3f}{t['oos_sumR']:>+8.0f} | "
              f"{f['wr']:>6.1f}%{f['avgR']:>+8.3f}{f['may_ret15']:>+7.0f}%")

    for risk_key, lab in (("r15", "1.5%"), ("r25", "2.5%")):
        print(f"\n=== PORTFOLIO {lab} (FIXED) ===")
        print(f"{'candidate':<24}{'May%':>8}{'DD%':>6}{'MayWR':>7} | {'full%':>8}{'fDD':>6}{'fWR':>6} | "
              f"{'rMed%':>7}{'rMin%':>7}{'rPos':>6}{'hit50':>7} | {'hMed%':>7}{'hMin%':>7}{'hNeg':>5}{'hWR':>6}")
        for name, r in out.items():
            q = r[risk_key]
            print(f"{name:<24}{q['may_ret']:>+7.0f}%{q['may_dd']:>5.1f}%{q['may_wr']:>6.1f}% | "
                  f"{q['full_ret']:>+7.0f}%{q['full_dd']:>5.1f}%{q['full_wr']:>5.1f}% | "
                  f"{q['roll_med']:>+6.0f}%{q['roll_min']:>+6.0f}%{q['roll_pos']:>3}/{q['roll_n']:<2} "
                  f"{q['roll_hits']:>3}/{q['roll_n']:<2} | "
                  f"{q['half_med']:>+6.0f}%{q['half_min']:>+6.0f}%{q['half_neg']:>3} {q['half_wr_med']:>5.1f}%")

    base_h = out["baseline"]["r15"]["halves"]
    labs = [h["label"] for h in base_h]
    print("\n=== HALF-YEAR RETURNS 1.5% (FIXED) ===")
    print(f"{'candidate':<24}" + "".join(f"{l:>9}" for l in labs))
    for name, r in out.items():
        hs = r["r15"]["halves"]
        print(f"{name:<24}" + "".join(f"{h['ret']:>+8.1f}%" for h in hs))
    print("\nBeat baseline count / avg diff / WR beat (1.5% and 2.5%):")
    for name, r in out.items():
        if name == "baseline":
            continue
        for key in ("r15", "r25"):
            h = r[key]["halves"]; bh = out["baseline"][key]["halves"]
            diffs = [a["ret"] - b["ret"] for a, b in zip(h, bh)]
            wrd = [a["wr"] - b["wr"] for a, b in zip(h, bh)]
            print(f"  {name:<24} {key}: retBeat {sum(1 for d in diffs if d>0)}/{len(diffs)} "
                  f"WRBeat {sum(1 for d in wrd if d>0)}/{len(wrd)} avgRetDiff {statistics.mean(diffs):>+7.1f}% "
                  f"avgWRDiff {statistics.mean(wrd):>+4.1f}pp")


if __name__ == "__main__":
    main()
