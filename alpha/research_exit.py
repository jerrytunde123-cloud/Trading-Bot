"""Extended exit simulator for research on the deployed 2h breakout.

Adds research-only exit controls while matching engine.simulate exactly for
the baseline config:
  * profit-lock staircase: move stop to entry + lock_r*risk after MFE trigger
  * break-even trigger in R
  * ATR trailing activated only after a minimum MFE
  * conditional time stop: extend only strong trades / exit slow trades early
  * partial profit (same semantics as engine)
"""
import os, sys, pickle, json, time, statistics, itertools
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E

RAW = None
SIGS = None
CFG0 = None


def load():
    global RAW, SIGS, CFG0
    with open(os.path.join(HERE, "research_entry_cache.pkl"), "rb") as fh:
        RAW = pickle.load(fh)
    SIGS = {}
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"]:
                sig[row["i"]] = row["side"]
        SIGS[sym] = sig
    S = json.load(open(os.path.join(HERE, "settings.json")))
    P0 = dict(S["strategy"])
    CFG0 = P0


def simulate_ext(d, sig, p):
    """p: strategy dict with optional research fields."""
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    atr = d["_atr"]
    atr2 = d.get("_atr2", atr)
    fee = p.get("fee", 0.0006)
    rr = p.get("rr", 10.0)
    atr_mult = p.get("atr_mult", 2.0)
    timeout = int(p.get("timeout_bars", 84) or 0)
    hard_timeout = int(p.get("extend_timeout_bars", 0) or 0)
    ext_mode = p.get("ext_timeout_mode", "mfe")
    ext_thr = p.get("extend_if_r", 0.0)
    ext_retest = bool(p.get("extend_retest", False))
    early_bars = int(p.get("early_exit_bars", 0) or 0)
    early_thr = p.get("early_exit_if_mfe_below", None)
    early_cur_max = p.get("early_exit_if_cur_below", None)
    fail_buf = p.get("fail_exit_buf", None)
    fail_look = int(p.get("bk_look", 10))
    fail_min_bars = int(p.get("fail_exit_min_bars", 1) or 1)
    fail_max_bars = int(p.get("fail_exit_max_bars", 0) or 0)
    partial_at = p.get("partial_at", 0.0) or 0.0
    partial_frac = p.get("partial_frac", 0.5)
    be_buffer = p.get("be_buffer", 0.0012)
    be_trigger_r = p.get("be_trigger_r", 0.0) or 0.0
    locks = p.get("profit_locks") or []  # [(trigger_mfe_r, lock_r)]
    locks = sorted(locks, key=lambda x: x[0])
    trail_atr = p.get("trail_atr", 0.0) or 0.0
    trail_start = p.get("trail_start_mfe_r", 0.0) or 0.0
    tp_dist_mult = rr

    trades = []
    i = 0
    open_until = -1
    while i < n - 1:
        s = sig[i]
        if s is None:
            i += 1
            continue
        if i <= open_until:
            i += 1
            continue
        entry = o[i + 1]
        if atr[i] is None:
            i += 1
            continue
        risk = atr_mult * atr[i]
        sl = entry - s * risk
        tp = entry + s * rr * risk
        sl_dist_pct = abs(entry - sl) / entry
        if fail_buf is not None:
            hh = max(h[i - fail_look:i])
            ll = min(l[i - fail_look:i])
            a_sig = atr[i]
        stop = sl
        stop_kind = "SL"
        be_level = None
        lock_level = None
        tp_dist = abs(tp - entry)
        remaining = 1.0
        realized = 0.0
        partial_done = False
        mfe_r = 0.0
        ext_active = False
        bars = 0
        exit_price = None
        reason = None
        j = i + 1
        while j < n:
            bars += 1
            # 1) stop first
            if (s == 1 and l[j] <= stop) or (s == -1 and h[j] >= stop):
                exit_price = stop
                gross = realized + remaining * ((exit_price / entry - 1) * s)
                reason = stop_kind
                break
            # 2) partial profit (auto BE on remainder, like engine)
            if (partial_at and not partial_done and tp_dist
                    and ((s == 1 and h[j] >= entry + partial_at * tp_dist)
                         or (s == -1 and l[j] <= entry - partial_at * tp_dist))):
                pprice = entry + s * partial_at * tp_dist
                realized += partial_frac * ((pprice / entry - 1) * s)
                remaining *= (1 - partial_frac)
                partial_done = True
                be_level = entry * (1 + s * be_buffer)
                newstop = max(stop, be_level) if s == 1 else min(stop, be_level)
                if newstop != stop:
                    stop = newstop
                    stop_kind = "BE"
            # 3) full target
            if tp and ((s == 1 and h[j] >= tp) or (s == -1 and l[j] <= tp)):
                exit_price = tp
                gross = realized + remaining * ((tp / entry - 1) * s)
                reason = "TP"
                break
            # update MFE from this bar's extreme
            if s == 1:
                mfe_r = max(mfe_r, (h[j] - entry) / risk)
            else:
                mfe_r = max(mfe_r, (entry - l[j]) / risk)
            # 3b) failed breakout close-back-inside exit
            if fail_buf is not None and bars >= fail_min_bars and (not fail_max_bars or bars <= fail_max_bars):
                lvl = (hh - fail_buf * a_sig) if s == 1 else (ll + fail_buf * a_sig)
                if (s == 1 and c[j] < lvl) or (s == -1 and c[j] > lvl):
                    exit_price = c[j]
                    gross = realized + remaining * ((exit_price / entry - 1) * s)
                    reason = "FAIL"
                    break
            # 4) BE trigger in R
            if be_trigger_r and be_level is None and mfe_r >= be_trigger_r:
                be_level = entry * (1 + s * be_buffer)
                newstop = max(stop, be_level) if s == 1 else min(stop, be_level)
                if newstop != stop:
                    stop = newstop
                    stop_kind = "BE"
            # 5) profit-lock staircase
            if locks:
                target_lock = None
                for trig, lock_r in locks:
                    if mfe_r >= trig:
                        lvl = entry + s * lock_r * risk
                        if target_lock is None or (s == 1 and lvl > target_lock) or (s == -1 and lvl < target_lock):
                            target_lock = lvl
                if target_lock is not None:
                    newstop = max(stop, target_lock) if s == 1 else min(stop, target_lock)
                    if newstop != stop:
                        stop = newstop
                        stop_kind = "LOCK"
                        lock_level = newstop
            # 6) ATR trail (optional activation threshold)
            if trail_atr and (not trail_start or mfe_r >= trail_start):
                a = atr2[j]
                if a:
                    cand = (h[j] - trail_atr * a) if s == 1 else (l[j] + trail_atr * a)
                    newstop = max(stop, cand) if s == 1 else min(stop, cand)
                    if newstop != stop:
                        stop = newstop
                        stop_kind = "TRAIL"
            # 7) early time stop for slow trades
            if early_bars and bars >= early_bars:
                cur_r = ((c[j] - entry) * s) / risk
                cond_mfe = early_thr is None or mfe_r < early_thr
                cond_cur = early_cur_max is None or cur_r < early_cur_max
                if cond_mfe and cond_cur:
                    exit_price = c[j]
                    gross = realized + remaining * ((exit_price / entry - 1) * s)
                    reason = "EARLY"
                    break
            # 8) base time stop / conditional extension
            if timeout and bars >= timeout:
                if hard_timeout and bars < hard_timeout:
                    if ext_mode == "mfe":
                        ok = mfe_r >= ext_thr
                    else:  # current close R
                        cur_r = ((c[j] - entry) * s) / risk
                        ok = cur_r >= ext_thr
                    if not ext_active:
                        if ok:
                            ext_active = True
                        else:
                            exit_price = c[j]
                            gross = realized + remaining * ((exit_price / entry - 1) * s)
                            reason = "TIME"
                            break
                    elif ext_retest and not ok:
                        exit_price = c[j]
                        gross = realized + remaining * ((exit_price / entry - 1) * s)
                        reason = "TIME"
                        break
                else:
                    exit_price = c[j]
                    gross = realized + remaining * ((exit_price / entry - 1) * s)
                    reason = "TIME"
                    break
            j += 1
        if exit_price is None:
            j = min(j, n - 1)
            exit_price = c[j]
            gross = realized + remaining * ((exit_price / entry - 1) * s)
            reason = "EOD"
        net = gross - 2 * fee
        r_mult = net / sl_dist_pct if sl_dist_pct else 0.0
        trades.append({
            "i_sig": i, "i_entry": i + 1, "i_exit": j, "side": s,
            "entry": entry, "exit": exit_price, "reason": reason,
            "bars": bars, "gross": gross, "net": net, "R": r_mult,
            "sl_dist_pct": sl_dist_pct, "ts": d["ts"][i + 1],
            "partial": partial_done,
        })
        open_until = j
        i += 1
    return trades


def run(name, over, sigs=None, risk=0.015):
    p = dict(CFG0)
    p.update(over)
    p["risk_frac"] = risk
    cfg = B.make_cfg(p)
    alltr = []
    trs = {}
    for sym, r in RAW.items():
        sg = SIGS[sym] if sigs is None else sigs[sym]
        tr = simulate_ext(r["d2"], sg, p)
        trs[sym] = (r["d2"], tr)
        alltr.extend(tr)
    m = E.metrics(alltr, cfg, 1)
    mo = E.metrics([t for t in alltr if t["ts"] >= B.SPLIT_TS], cfg, 1)
    return {"name": name, "over": over, "n": m["n"], "wr": m["wr"],
            "avgR": m["avg_R"], "pf": m["pf"], "sumR": m["avg_R"] * m["n"],
            "oos_wr": mo["wr"], "oos_R": mo["avg_R"],
            "reason": {r: sum(1 for t in alltr if t["reason"] == r)
                       for r in ("SL", "TP", "TIME", "BE", "LOCK", "TRAIL", "EARLY", "FAIL", "EOD")}}


def main():
    load()
    # parity check
    base_ref = {}
    cfg_ref = B.make_cfg(CFG0)
    for sym, r in RAW.items():
        tr = E.simulate(r["d2"], SIGS[sym], cfg_ref)
        base_ref[sym] = tr
    p0 = dict(CFG0)
    diffs = 0
    for sym, r in RAW.items():
        tr = simulate_ext(r["d2"], SIGS[sym], p0)
        a, b = base_ref[sym], tr
        if len(a) != len(b):
            print("PARITY LEN", sym, len(a), len(b)); diffs += 1; continue
        for x, y in zip(a, b):
            for k in ("i_sig", "i_exit", "side", "reason", "bars"):
                if x[k] != y[k]:
                    print("PARITY", sym, k, x[k], y[k]); diffs += 1; break
            if abs(x["R"] - y["R"]) > 1e-9:
                print("PARITY R", sym, x["R"], y["R"]); diffs += 1; break
    print("parity diffs:", diffs, flush=True)
    if diffs:
        return

    variants = []
    def add(name, over):
        variants.append((name, over))

    add("baseline", {})
    # single BE lock in R with buffer so BE counts as win
    for trig in (1, 1.5, 2, 2.5, 3, 4, 5, 6):
        add(f"BE@{trig}R b13", {"be_trigger_r": trig, "be_buffer": 0.0013})
    # profit-lock staircase single step / multi step
    for trig in (2, 2.5, 3, 4, 5, 6):
        for lock in (0.25, 0.5, 1.0, 1.5, 2.0):
            if lock < trig:
                add(f"lock {lock}@{trig}", {"profit_locks": [(trig, lock)]})
    for locks in ([(1.5, 0.5), (3, 1.5), (5, 3)],
                  [(2, 0.5), (4, 2), (6, 4)],
                  [(2, 1), (4, 2), (6, 4)],
                  [(3, 1), (5, 2), (7, 4)],
                  [(1, 0), (2, 1), (4, 2), (6, 4)]):
        add("stair " + str(locks), {"profit_locks": locks})
    # trailing only after MFE threshold
    for tr in (2, 3, 4, 5, 6):
        for st in (1, 2, 3, 4):
            if st < tr:
                add(f"trail{tr} after{st}", {"trail_atr": tr, "trail_start_mfe_r": st})
    # conditional time stop: extend after 84 if condition met
    for mode in ("mfe", "cur"):
        for thr in (0, 0.5, 1.0, 1.5, 2.0, 3.0):
            for hard in (126, 168, 252):
                over = {"extend_timeout_bars": hard, "ext_timeout_mode": mode,
                        "extend_if_r": thr}
                add(f"ext {mode}>={thr} to{hard}", over)
    # early exit slow trades
    for eb in (24, 36, 48, 60):
        for thr in (0.5, 1.0, 1.5, 2.0):
            add(f"early{eb} if MFE<{thr}", {"early_exit_bars": eb,
                                             "early_exit_if_mfe_below": thr})
    # extensions with a BE/profit lock on the extended winner
    for thr in (0.5, 1.0, 2.0):
        add(f"ext cur>={thr} 168 + BE1", {"extend_timeout_bars": 168, "ext_timeout_mode": "cur",
                                            "extend_if_r": thr, "be_trigger_r": 1.0, "be_buffer": 0.0013})
        add(f"ext cur>={thr} 168 + lock1@2", {"extend_timeout_bars": 168, "ext_timeout_mode": "cur",
                                                "extend_if_r": thr, "profit_locks": [(2, 1)]})
    print(f"variants: {len(variants)}", flush=True)
    t0 = time.time()
    out = []
    for name, over in variants:
        r = run(name, over)
        out.append(r)
        if name == "baseline" or (r["wr"] > 28.3775 and r["sumR"] > 1091.23):
            flag = "**" if name != "baseline" else "  "
            print(f"{flag}{name:<28} n={r['n']:>4} WR {r['wr']:>5.1f}% avgR {r['avgR']:>+6.3f} "
                  f"PF {r['pf']:>4.2f} sumR {r['sumR']:>+6.0f} | OOS {r['oos_wr']:>5.1f}%/{r['oos_R']:>+6.3f} "
                  f"{r['reason']}", flush=True)
    print(f"done {time.time()-t0:.1f}s", flush=True)
    json.dump(out, open(os.path.join(HERE, "research_exit.json"), "w"), indent=1)
    print("\nTop by sumR (WR>baseline):")
    for r in sorted([x for x in out if x["wr"] > 28.3775], key=lambda x: -x["sumR"])[:25]:
        print(f"  {r['name']:<28} WR {r['wr']:>5.1f}% avgR {r['avgR']:>+6.3f} sumR {r['sumR']:>+6.0f} "
              f"OOS {r['oos_wr']:>5.1f}%/{r['oos_R']:>+6.3f} {r['reason']}")
    print("\nTop by WR among sumR >= baseline:")
    for r in sorted([x for x in out if x["sumR"] >= 1091.23], key=lambda x: -x["wr"])[:25]:
        print(f"  {r['name']:<28} WR {r['wr']:>5.1f}% avgR {r['avgR']:>+6.3f} sumR {r['sumR']:>+6.0f} "
              f"OOS {r['oos_wr']:>5.1f}%/{r['oos_R']:>+6.3f} {r['reason']}")


if __name__ == "__main__":
    main()
