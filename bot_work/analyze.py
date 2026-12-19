import sys
import glob
import csv
import os
import math
import engine as E


def merge():
    rows = {}
    for p in sorted(glob.glob("c*.csv")):
        with open(p) as f:
            r = csv.reader(f)
            next(r)
            for row in r:
                rows[int(row[0])] = row
    out = "merged.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "open", "high", "low", "close", "volume", "turnover"])
        for t in sorted(rows):
            w.writerow(rows[t][:7])
    print(f"merged {len(rows)} candles -> {out}")
    return out


def resample(d, minutes):
    ms = minutes * 60 * 1000
    out = {"ts": [], "o": [], "h": [], "l": [], "c": [], "v": []}
    cur = None
    for i, t in enumerate(d["ts"]):
        b = t - t % ms
        if cur != b:
            if cur is not None:
                out["h"].append(hh)
                out["l"].append(ll)
                out["c"].append(cc)
                out["v"].append(vv)
            cur = b
            out["ts"].append(b)
            out["o"].append(d["o"][i])
            hh = d["h"][i]
            ll = d["l"][i]
            cc = d["c"][i]
            vv = d["v"][i]
        else:
            hh = max(hh, d["h"][i])
            ll = min(ll, d["l"][i])
            cc = d["c"][i]
            vv += d["v"][i]
    out["h"].append(hh)
    out["l"].append(ll)
    out["c"].append(cc)
    out["v"].append(vv)
    return out


def subset_metrics(trades, cfg, years, lo=None, hi=None):
    if lo is None:
        ts = trades
    elif hi is None:
        ts = [t for t in trades if t["i_entry"] >= lo]
    else:
        ts = [t for t in trades if lo <= t["i_entry"] < hi]
    return E.metrics(ts, cfg, years)


def run(d, sig, cfg, label, split, y0, yrs_all):
    d = dict(d)
    tr = E.simulate(d, sig, cfg)
    m_all = E.metrics(tr, cfg, yrs_all)
    m_tr = subset_metrics(tr, cfg, y0, 0, split)
    m_te = subset_metrics(tr, cfg, yrs_all - y0, split, None)
    print(E.fmt(m_all, label + " ALL"))
    print(E.fmt(m_tr, "  train"))
    print(E.fmt(m_te, "  test "))
    return m_all, m_tr, m_te, tr


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else ("merged.csv" if os.path.exists("merged.csv") else merge())
    d = E.load_csv(path)
    n = len(d["c"])
    years = (d["ts"][-1] - d["ts"][0]) / (365.25 * 86400 * 1000)
    print(f"data: {n} candles, {years:.2f} years, "
          f"{d['ts'][0]} -> {d['ts'][-1]}")
    # gap check
    gaps = 0
    for i in range(1, n):
        if d["ts"][i] - d["ts"][i - 1] > 15 * 60 * 1000:
            gaps += 1
    print(f"gaps>1bar: {gaps}")

    split = int(n * 0.70)
    y0 = (d["ts"][split] - d["ts"][0]) / (365.25 * 86400 * 1000)

    base_cfg = E.Cfg()
    print("\n=== ORIGINAL STRATEGY (as written, closed candles) ===")
    sig = E.original_signals(d, 100, 1.5)
    run(d, sig, base_cfg, "original", split, y0, years)

    print("\n=== ORIGINAL, all signals allowed (overlapping) ===")
    cfg2 = E.Cfg(single_position=False)
    run(d, sig, cfg2, "original overlap", split, y0, years)

    ind = E.precompute(d)

    print("\n=== IMPROVED VARIANTS (train/test) ===")
    results = []

    def add(name, s, cfg):
        d2 = dict(d)
        d2["_atr"] = ind.atr
        d2["_atr2"] = ind.atr
        m_all, m_tr, m_te, tr = run(d2, s, cfg, name, split, y0, years)
        results.append((name, m_tr, m_te, cfg))

    add("cross trend", E.cross_signals(ind, d, 1.5, use_trend=True),
        E.Cfg())
    add("cross trend vol1.2", E.cross_signals(ind, d, 1.2, use_trend=True),
        E.Cfg())
    add("cross trend adx20", E.cross_signals(ind, d, 1.5, use_trend=True, adx_min=20),
        E.Cfg())
    add("cross trend rsi55/45", E.cross_signals(ind, d, 1.5, use_trend=True, rsi_long=55, rsi_short=45),
        E.Cfg())
    add("cross trend atr2 rr2", E.cross_signals(ind, d, 1.5, use_trend=True),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=2))
    add("cross trend atr2 rr3", E.cross_signals(ind, d, 1.5, use_trend=True),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=3))
    add("cross trend atr2 rr3 trail2", E.cross_signals(ind, d, 1.5, use_trend=True),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=3, trail_atr=2))
    add("cross trend atr2 rr2 adx20", E.cross_signals(ind, d, 1.5, use_trend=True, adx_min=20),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=2))
    add("cross notrend atr2 rr2", E.cross_signals(ind, d, 1.5, use_trend=False),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=2))
    add("cross notrend adx20 atr2 rr2", E.cross_signals(ind, d, 1.5, use_trend=False, adx_min=20),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=2))
    add("donchian20 trend atr2 rr2", E.donchian_signals(ind, d, 20, True),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=2))
    add("donchian20 trend atr2 rr3 trail2", E.donchian_signals(ind, d, 20, True),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=3, trail_atr=2))
    add("donchian55 trend atr2 rr3 trail2", E.donchian_signals(ind, d, 55, True),
        E.Cfg(sl_mode="atr", atr_mult=2, rr=3, trail_atr=2))
    add("donchian20 trend atr3 rr2", E.donchian_signals(ind, d, 20, True),
        E.Cfg(sl_mode="atr", atr_mult=3, rr=2))

    print("\n=== HIGHER TIMEFRAMES ===")
    for mins in (60, 240):
        dh = resample(d, mins)
        nh = len(dh["c"])
        yh = (dh["ts"][-1] - dh["ts"][0]) / (365.25 * 86400 * 1000)
        sph = int(nh * 0.70)
        y0h = (dh["ts"][sph] - dh["ts"][0]) / (365.25 * 86400 * 1000)
        indh = E.precompute(dh, trend=200)
        dh["_atr"] = indh.atr
        dh["_atr2"] = indh.atr
        for vname, s, cfg in [
            ("cross trend", E.cross_signals(indh, dh, 1.5, use_trend=True), E.Cfg()),
            ("cross trend atr2 rr2", E.cross_signals(indh, dh, 1.5, use_trend=True),
             E.Cfg(sl_mode="atr", atr_mult=2, rr=2)),
            ("cross trend atr2 rr3 trail2", E.cross_signals(indh, dh, 1.5, use_trend=True),
             E.Cfg(sl_mode="atr", atr_mult=2, rr=3, trail_atr=2)),
            ("donchian20 trend atr2 rr2", E.donchian_signals(indh, dh, 20, True),
             E.Cfg(sl_mode="atr", atr_mult=2, rr=2)),
            ("donchian20 trend atr2 rr3 trail2", E.donchian_signals(indh, dh, 20, True),
             E.Cfg(sl_mode="atr", atr_mult=2, rr=3, trail_atr=2)),
        ]:
            tr = E.simulate(dh, s, cfg)
            m_all = E.metrics(tr, cfg, yh)
            m_tr = subset_metrics(tr, cfg, y0h, 0, sph)
            m_te = subset_metrics(tr, cfg, yh - y0h, sph, None)
            print(E.fmt(m_all, f"{mins}m {vname} ALL"))
            print(E.fmt(m_tr, "  train"))
            print(E.fmt(m_te, "  test "))

    print("\n=== TOP BY TRAIN (n_train>=40, ranked by avgR) ===")
    ranked = [r for r in results if r[1].get("n", 0) >= 40]
    ranked.sort(key=lambda r: r[1]["avg_R"], reverse=True)
    for name, mtr, mte, cfg in ranked[:8]:
        print(f"{name:<40} trainR={mtr['avg_R']:+.3f} testR={mte.get('avg_R',0):+.3f} "
              f"testWR={mte.get('wr',0):.1f}% testRet={mte.get('ret_pct',0):+.1f}%")


if __name__ == "__main__":
    main()
