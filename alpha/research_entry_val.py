"""Validate shortlisted entry filters from research_entry.py at portfolio level."""
import os, sys, pickle, json, statistics, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, features as F, engine as E
import research_entry as R

with open(os.path.join(HERE, "research_entry_cache.pkl"), "rb") as fh:
    RAW = pickle.load(fh)

P0 = R.P0
START = int(datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)
SPLIT = B.SPLIT_TS
END_TS = max(r["d2"]["ts"][-1] for r in RAW.values()) + 2 * 3600000


def month_starts(y0=2021, m0=1, y1=2026, m1=7):
    out = []
    y, m = y0, m0
    while (y, m) <= (y1, m1):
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


def analyse(name, pred, risk=0.015):
    p = dict(P0)
    p["risk_frac"] = risk
    cfg = B.make_cfg(p)
    trs, alltr = {}, []
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and pred(row):
                sig[row["i"]] = row["side"]
        tr = E.simulate(r["d2"], sig, cfg)
        trs[sym] = (r["d2"], tr)
        alltr.extend(tr)
    m = E.metrics(alltr, cfg, 1)
    istr = [t for t in alltr if t["ts"] < SPLIT]
    oos = [t for t in alltr if t["ts"] >= SPLIT]
    mi = E.metrics(istr, cfg, 1)
    mo = E.metrics(oos, cfg, 1)
    may = B.portfolio(trs, cfg, START, END_TS, 3, None, 1000.0)
    rets, dds, hits = [], [], 0
    for t0 in month_starts(y0=2020, m0=7, y1=2026, m1=7):
        q = B.portfolio(trs, cfg, t0, add_months(t0, 6), 3, None, 1000.0)
        if q["n"]:
            rets.append(q["ret_pct"]); dds.append(q["maxdd_pct"])
            if q["final"] - 1000 >= 500:
                hits += 1
    hs = []
    for lab, t0, t1 in half_windows():
        q = B.portfolio(trs, cfg, t0, t1, 3, None, 1000.0)
        if q["n"]:
            hs.append((lab, q["ret_pct"], q["maxdd_pct"]))
    hrets = [x[1] for x in hs]
    return {"name": name, "n": m["n"], "wr": m["wr"], "avgR": m["avg_R"],
            "pf": m["pf"], "sumR": m["avg_R"] * m["n"],
            "is_wr": mi["wr"], "is_R": mi["avg_R"],
            "oos_wr": mo["wr"], "oos_R": mo["avg_R"], "oos_n": mo["n"],
            "may": may["ret_pct"], "may_dd": may["maxdd_pct"], "may_n": may["n"],
            "roll_med": statistics.median(rets), "roll_min": min(rets),
            "roll_mdd": statistics.median(dds), "roll_wdd": max(dds),
            "roll_hits": hits, "roll_n": len(rets),
            "half_med": statistics.median(hrets), "half_min": min(hrets),
            "half_neg": sum(1 for x in hrets if x < 0), "half_n": len(hrets),
            "half_wdd": max(x[2] for x in hs), "halves": hs}


def build():
    C = []
    def add(n, p):
        C.append((n, p))
    add("baseline", lambda r: True)
    add("body>=0.5", lambda r: r["body"] >= 0.5)
    add("rel_rsi>=58", lambda r: r["rel_rsi"] >= 58)
    add("close_pos>=0.6", lambda r: r["close_pos"] >= 0.6)
    add("hour not 0-6", lambda r: not (0 <= r["hour"] < 6))
    add("hour 12-22", lambda r: 12 <= r["hour"] < 22)
    add("rvol>=1.2", lambda r: r["rvol"] >= 1.2)
    add("atr_ratio>=1.25", lambda r: r["atr_ratio"] >= 1.25)
    add("hadx<=20", lambda r: r["hadx"] <= 20)
    add("htf_gap<=1.0", lambda r: r["htf_gap"] <= 1.0)
    add("fng_keep 30-70", lambda r: 30 <= r["fng"] <= 70)
    add("fng_avoid 20-80", lambda r: not (20 <= r["fng"] <= 80))
    add("not_dow1", lambda r: r["dow"] != 1)
    add("body0.5+rsi58", lambda r: r["body"] >= 0.5 and r["rel_rsi"] >= 58)
    add("body0.5+close0.6", lambda r: r["body"] >= 0.5 and r["close_pos"] >= 0.6)
    add("rsi58+close0.6", lambda r: r["rel_rsi"] >= 58 and r["close_pos"] >= 0.6)
    add("body0.5+rsi58+close0.6",
        lambda r: r["body"] >= 0.5 and r["rel_rsi"] >= 58 and r["close_pos"] >= 0.6)
    add("body0.5+hour12-22", lambda r: r["body"] >= 0.5 and 12 <= r["hour"] < 22)
    add("rsi58+hour12-22", lambda r: r["rel_rsi"] >= 58 and 12 <= r["hour"] < 22)
    add("close0.6+hour12-22", lambda r: r["close_pos"] >= 0.6 and 12 <= r["hour"] < 22)
    add("body0.5+hour_not0-6", lambda r: r["body"] >= 0.5 and not (0 <= r["hour"] < 6))
    add("body0.5+rsi58+hour12-22",
        lambda r: r["body"] >= 0.5 and r["rel_rsi"] >= 58 and 12 <= r["hour"] < 22)
    add("body+rsi+close+hour12-22",
        lambda r: (r["body"] >= 0.5 and r["rel_rsi"] >= 58 and r["close_pos"] >= 0.6
                   and 12 <= r["hour"] < 22))
    add("hadx<=20+body0.5", lambda r: r["hadx"] <= 20 and r["body"] >= 0.5)
    add("atr_ratio>=1.25+body0.5", lambda r: r["atr_ratio"] >= 1.25 and r["body"] >= 0.5)
    add("hour not0-6 + not_dow1", lambda r: not (0 <= r["hour"] < 6) and r["dow"] != 1)
    add("hour12-22+not_dow1", lambda r: 12 <= r["hour"] < 22 and r["dow"] != 1)
    return C


def main():
    C = build()
    out = []
    print(f"{'variant':<28}{'n':>5} {'WR':>6} {'avgR':>7} {'sumR':>7} | "
          f"{'OOS_WR':>6} {'OOS_R':>7} | {'May%':>7} {'DD%':>5} | "
          f"{'rMed%':>7} {'rMin%':>7} {'rWDD':>5} {'hit':>6} | "
          f"{'hMed%':>7} {'hMin%':>7} {'neg':>4}", flush=True)
    for name, pred in C:
        r = analyse(name, pred)
        out.append(r)
        print(f"{name:<28}{r['n']:>5} {r['wr']:>5.1f}% {r['avgR']:>+7.3f} {r['sumR']:>+7.0f} | "
              f"{r['oos_wr']:>5.1f}% {r['oos_R']:>+7.3f} | {r['may']:>+6.0f}% {r['may_dd']:>4.0f}% | "
              f"{r['roll_med']:>+6.1f}% {r['roll_min']:>+6.1f}% {r['roll_wdd']:>4.1f}% "
              f"{r['roll_hits']:>2}/{r['roll_n']:<2} | "
              f"{r['half_med']:>+6.1f}% {r['half_min']:>+6.1f}% {r['half_neg']:>2}/{r['half_n']:<2}", flush=True)
    json.dump(out, open(os.path.join(HERE, "research_entry_val.json"), "w"), indent=1)
    base = out[0]
    print("\nBoth full WR > base and full sumR > base:")
    for r in out[1:]:
        if r["wr"] > base["wr"] and r["sumR"] > base["sumR"]:
            print(f"  {r['name']:<28} WR {r['wr']:.1f} vs {base['wr']:.1f}, sumR {r['sumR']:.0f} vs {base['sumR']:.0f}, "
                  f"May {r['may']:+.0f}% vs {base['may']:+.0f}%, rMed {r['roll_med']:+.1f}% vs {base['roll_med']:+.1f}%")


if __name__ == "__main__":
    main()
