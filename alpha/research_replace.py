"""Signal-driven replacement simulator for the deployed 2h breakout.

When a trade is still open and a new qualifying breakout signal appears on the
same symbol, optionally close the old trade at that bar's close and enter the
new signal at the next open.  Also supports the unconditional early-exit rule
for comparison.  Baseline parity is exact when no new rules are enabled.
"""
import os, sys, json, time, statistics
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R


def simulate_v2(d, sig, p):
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    atr = d["_atr"]
    atr2 = d.get("_atr2", atr)
    fee = p.get("fee", 0.0006)
    rr = p.get("rr", 10.0)
    atr_mult = p.get("atr_mult", 2.0)
    timeout = int(p.get("timeout_bars", 84) or 0)
    partial_at = p.get("partial_at", 0.0) or 0.0
    partial_frac = p.get("partial_frac", 0.5)
    be_at = p.get("be_at", 0.0) or 0.0
    be_buffer = p.get("be_buffer", 0.0012)
    trail_atr = p.get("trail_atr", 0.0) or 0.0
    early_bars = int(p.get("early_exit_bars", 0) or 0)
    early_thr = p.get("early_exit_if_mfe_below", None)
    early_cur_max = p.get("early_exit_if_cur_below", None)
    rep_min_bars = int(p.get("replace_min_bars", 0) or 0)
    rep_mfe_max = p.get("replace_mfe_below", None)
    rep_cur_max = p.get("replace_cur_below", None)
    rep_same_side = bool(p.get("replace_same_side", False))
    rep_enabled = (p.get("replace_enabled", False)
                   and (rep_min_bars > 0 or rep_mfe_max is not None or rep_cur_max is not None))

    trades = []
    i = 0
    while i < n - 1:
        s = sig[i]
        if s is None or atr[i] is None:
            i += 1
            continue
        entry = o[i + 1]
        risk = atr_mult * atr[i]
        sl = entry - s * risk
        tp = entry + s * rr * risk
        sl_dist_pct = abs(entry - sl) / entry
        stop = sl
        be_level = None
        exit_price = None
        reason = None
        bars = 0
        mfe_r = 0.0
        remaining = 1.0
        realized = 0.0
        partial_done = False
        tp_dist = abs(tp - entry)
        exit_j = None
        replaced = False
        for j in range(i + 1, n):
            bars += 1
            exit_j = j
            # 1) stop first (worst case)
            if (s == 1 and l[j] <= stop) or (s == -1 and h[j] >= stop):
                exit_price = stop
                gross = realized + remaining * ((exit_price / entry - 1) * s)
                if be_level is not None and abs(stop - be_level) < 1e-9:
                    reason = "BE"
                elif stop == sl:
                    reason = "SL"
                else:
                    reason = "TRAIL"
                break
            # 2) partial profit, then move stop to break-even (engine parity)
            if (partial_at and not partial_done and tp_dist
                    and ((s == 1 and h[j] >= entry + partial_at * tp_dist)
                         or (s == -1 and l[j] <= entry - partial_at * tp_dist))):
                pprice = entry + s * partial_at * tp_dist
                realized += partial_frac * ((pprice / entry - 1) * s)
                remaining *= (1 - partial_frac)
                partial_done = True
                be_level = entry * (1 + s * be_buffer)
                stop = max(stop, be_level) if s == 1 else min(stop, be_level)
            # 3) full target
            if tp and ((s == 1 and h[j] >= tp) or (s == -1 and l[j] <= tp)):
                exit_price = tp
                gross = realized + remaining * ((tp / entry - 1) * s)
                reason = "TP"
                break
            # MFE / current R at close
            if s == 1:
                mfe_r = max(mfe_r, (h[j] - entry) / risk)
            else:
                mfe_r = max(mfe_r, (entry - l[j]) / risk)
            cur_r = ((c[j] - entry) * s) / risk
            # 4) optional break-even / trailing on the remainder (engine parity)
            if s == 1:
                if be_at and be_level is None and tp_dist and h[j] >= entry + be_at * tp_dist:
                    be_level = entry * (1 + be_buffer)
                    stop = max(stop, be_level)
                if trail_atr and atr2:
                    a = atr2[j]
                    if a:
                        stop = max(stop, h[j] - trail_atr * a)
            else:
                if be_at and be_level is None and tp_dist and l[j] <= entry - be_at * tp_dist:
                    be_level = entry * (1 - be_buffer)
                    stop = min(stop, be_level)
                if trail_atr and atr2:
                    a = atr2[j]
                    if a:
                        stop = min(stop, l[j] + trail_atr * a)
            # 5) unconditional early exit (slow trades)
            if early_bars and bars >= early_bars:
                cond_mfe = early_thr is None or mfe_r < early_thr
                cond_cur = early_cur_max is None or cur_r < early_cur_max
                if cond_mfe and cond_cur:
                    exit_price = c[j]
                    gross = realized + remaining * ((exit_price / entry - 1) * s)
                    reason = "EARLY"
                    break
            # 6) signal-driven replacement on same symbol
            if rep_enabled and j < n - 1 and sig[j] is not None:
                if bars >= rep_min_bars and (not rep_same_side or sig[j] == s):
                    cond_mfe = rep_mfe_max is None or mfe_r < rep_mfe_max
                    cond_cur = rep_cur_max is None or cur_r < rep_cur_max
                    if cond_mfe and cond_cur:
                        exit_price = c[j]
                        gross = realized + remaining * ((exit_price / entry - 1) * s)
                        reason = "REPLACE"
                        replaced = True
                        break
            # 7) base time stop
            if timeout and bars >= timeout:
                exit_price = c[j]
                gross = realized + remaining * ((exit_price / entry - 1) * s)
                reason = "TIME"
                break
        if exit_price is None:
            exit_j = n - 1
            exit_price = c[exit_j]
            gross = realized + remaining * ((exit_price / entry - 1) * s)
            reason = "EOD"
        net = gross - 2 * fee
        r_mult = net / sl_dist_pct if sl_dist_pct else 0.0
        trades.append({
            "i_sig": i, "i_entry": i + 1, "i_exit": exit_j, "side": s,
            "entry": entry, "exit": exit_price, "reason": reason,
            "bars": bars, "gross": gross, "net": net, "R": r_mult,
            "sl_dist_pct": sl_dist_pct, "ts": d["ts"][i + 1],
            "partial": partial_done,
        })
        i = exit_j if replaced else exit_j + 1
    return trades


def run(name, over, risk=0.015, fee=None):
    p = dict(R.CFG0)
    p.update(over)
    if fee is not None:
        p["fee"] = fee
    cfg = B.make_cfg({**p, "risk_frac": risk})
    alltr = []
    trs = {}
    for sym, r in R.RAW.items():
        tr = simulate_v2(r["d2"], R.SIGS[sym], p)
        trs[sym] = (r["d2"], tr)
        alltr.extend(tr)
    m = E.metrics(alltr, cfg, 1)
    oos = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    mo = E.metrics(oos, cfg, 1)
    return {"name": name, "over": over, "n": m["n"], "wr": m["wr"],
            "avgR": m["avg_R"], "pf": m["pf"], "sumR": m["avg_R"] * m["n"],
            "oos_n": mo["n"], "oos_wr": mo["wr"], "oos_R": mo["avg_R"],
            "oos_sumR": mo["avg_R"] * mo["n"],
            "reasons": {k: sum(1 for t in alltr if t["reason"] == k)
                        for k in ("SL", "TP", "TIME", "EARLY", "REPLACE", "EOD")}}


def main():
    R.load()
    # parity against engine baseline
    cfg0 = B.make_cfg(R.CFG0)
    diffs = 0
    for sym, r in R.RAW.items():
        a = E.simulate(r["d2"], R.SIGS[sym], cfg0)
        b = simulate_v2(r["d2"], R.SIGS[sym], dict(R.CFG0))
        if len(a) != len(b):
            print("LEN DIFF", sym, len(a), len(b)); diffs += 1; continue
        for x, y in zip(a, b):
            for k in ("i_sig", "i_entry", "i_exit", "side", "reason", "bars"):
                if x[k] != y[k]:
                    print("DIFF", sym, k, x[k], y[k]); diffs += 1; break
            if abs(x["R"] - y["R"]) > 1e-9:
                print("R DIFF", sym, x["R"], y["R"]); diffs += 1; break
    print("parity diffs", diffs, flush=True)
    if diffs:
        return

    base = run("baseline", {})
    print(f"baseline n={base['n']} WR={base['wr']:.1f}% avgR={base['avgR']:+.3f} sumR={base['sumR']:+.0f} "
          f"OOS n={base['oos_n']} {base['oos_wr']:.1f}%/{base['oos_R']:+.3f} sumR={base['oos_sumR']:+.0f}", flush=True)

    variants = []
    def add(name, over): variants.append((name, over))
    # pure replacement grid: only close old if new signal comes while open
    for rmin in (0, 12, 24, 36, 42, 48, 60):
        for rmfe in (1.0, 1.5, 2.0, 2.5, 3.0):
            for same in (False, True):
                o = {"replace_enabled": True, "replace_min_bars": rmin,
                     "replace_mfe_below": rmfe, "replace_same_side": same}
                add(f"rep rmin{rmin} mfe<{rmfe} {'same' if same else 'any'}", o)
    for rmin in (24, 36, 42, 48):
        for rcur in (-0.25, 0.0, 0.25, 0.5):
            for same in (False, True):
                o = {"replace_enabled": True, "replace_min_bars": rmin,
                     "replace_cur_below": rcur, "replace_same_side": same}
                add(f"rep rmin{rmin} cur<{rcur} {'same' if same else 'any'}", o)
    # replacement combined with unconditional early exit (same conditions)
    for eb, emfe in ((42, 2.0), (36, 2.0)):
        for rmin in (42, 48):
            o = {"early_exit_bars": eb, "early_exit_if_mfe_below": emfe,
                 "replace_enabled": True, "replace_min_bars": rmin,
                 "replace_mfe_below": emfe}
            add(f"early{eb}/{emfe}+rep{rmin}", o)
    # unconditional early exit before replacement only (for comparison)
    add("early42 mfe<2.0", {"early_exit_bars": 42, "early_exit_if_mfe_below": 2.0})
    add("early36 mfe<2.0", {"early_exit_bars": 36, "early_exit_if_mfe_below": 2.0})
    add("early48 mfe<1.0", {"early_exit_bars": 48, "early_exit_if_mfe_below": 1.0})

    out = []
    t0 = time.time()
    for idx, (name, over) in enumerate(variants):
        r = run(name, over)
        out.append(r)
        if idx % 40 == 0:
            print(f"  {idx}/{len(variants)} {time.time()-t0:.0f}s", flush=True)
    print(f"done {len(variants)} in {time.time()-t0:.1f}s", flush=True)
    json.dump({"baseline": base, "rows": out}, open(os.path.join(HERE, "research_replace.json"), "w"), indent=1)
    print(f"\n{'variant':<34}{'n':>5}{'WR':>7}{'avgR':>8}{'PF':>6}{'sumR':>7} | {'OOS_n':>5}{'OOS_WR':>7}{'OOS_R':>8}{'OOS_sum':>8}  reasons")
    for r in out:
        if r["wr"] > base["wr"] and r["sumR"] > base["sumR"]:
            print(f"{r['name']:<34}{r['n']:>5}{r['wr']:>6.1f}%{r['avgR']:>+8.3f}{r['pf']:>6.2f}{r['sumR']:>+7.0f} | "
                  f"{r['oos_n']:>5}{r['oos_wr']:>6.1f}%{r['oos_R']:>+8.3f}{r['oos_sumR']:>+8.0f}  {r['reasons']}")
    print("\nTop by sumR:")
    for r in sorted(out, key=lambda r: -r["sumR"])[:20]:
        print(f"  {r['name']:<34} n={r['n']:>4} WR={r['wr']:>5.1f}% avgR={r['avgR']:>+6.3f} sumR={r['sumR']:>+5.0f} "
              f"OOS {r['oos_wr']:>5.1f}%/{r['oos_R']:>+6.3f} sum={r['oos_sumR']:>+4.0f} {r['reasons']}")


if __name__ == "__main__":
    main()
