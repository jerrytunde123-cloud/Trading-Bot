"""Broad entry-quality screen on the deployed 2h breakout baseline.

Loads full 2020-2026 data_ext once, builds causal features at every raw
breakout signal, then tests additional entry filters against the deployed
baseline (ema_dist>=1.0, skip Mon/Sun, 4h cross bias, 10R target, 84b time
stop). Reports full-sample and 2025+ OOS WR/avgR/PF and sumR so we can look
for filters that raise BOTH win rate and profitability.

Research only; settings/bots untouched.
"""
import json, os, sys, statistics, time
from datetime import datetime, timezone
from multiprocessing import get_context

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HOME = os.path.dirname(HERE)
import backtest as B, features as F, engine as E

F.DATA_DIR = os.path.join(HOME, "bot_work", "data_ext")
S = json.load(open(os.path.join(HERE, "settings.json")))
P0 = dict(S["strategy"])
Praw = dict(P0)
Praw["ema_dist_min"] = 0.0
Praw["skip_dow"] = None
DATA = {}


def _rolling_mean(x, p):
    out = [None] * len(x)
    run = 0.0
    cnt = 0
    for i, v in enumerate(x):
        if v is not None:
            run += v
            cnt += 1
        if i >= p and x[i - p] is not None:
            run -= x[i - p]
            cnt -= 1
        if i >= p - 1 and cnt == p:
            out[i] = run / p
    return out


def load():
    t0 = time.time()
    pairs = F.available_pairs()
    raw = {}
    for sym in pairs:
        d = F.load_pair(sym, 120)
        f = F.add_features(d, htf_min=P0["htf"], htf_mode=P0["htf_mode"],
                           htf_fast=P0["htf_fast"], htf_slow=P0["htf_slow"])
        sig_raw = F.strategy_signals("breakout", d, f, Praw)
        d2 = dict(d)
        d2["_atr"] = f.atr
        d2["_atr2"] = f.atr
        raw[sym] = {"d": d, "d2": d2, "f": f, "sig_raw": sig_raw}

    # ---- global timestamp maps for BTC alignment, breadth, rel strength
    ts_maps = {s: {t: i for i, t in enumerate(raw[s]["d"]["ts"])} for s in pairs}
    btc = raw["BTCUSDT"]
    btc_bias_map = {btc["d"]["ts"][i]: btc["f"].htf_bias[i]
                    for i in range(len(btc["d"]["ts"]))}
    btc_close = btc["d"]["c"]
    sum_bias, cnt_bias = {}, {}
    for s in pairs:
        d = raw[s]["d"]
        bias = raw[s]["f"].htf_bias
        for i, t in enumerate(d["ts"]):
            b = bias[i] or 0
            sum_bias[t] = sum_bias.get(t, 0) + b
            cnt_bias[t] = cnt_bias.get(t, 0) + (1 if bias[i] in (1, -1) else 0)

    for sym in pairs:
        r = raw[sym]
        d, f, sig_raw = r["d"], r["f"], r["sig_raw"]
        n = len(d["ts"])
        o, h, l, c, a = d["o"], d["h"], d["l"], d["c"], f.atr
        look = P0.get("bk_look", 10)

        # 4h structure mapped causally to 2h bars
        hd = F.resample(d, P0["htf"])
        hi = E.precompute(hd, fast=P0["htf_fast"], slow=P0["htf_slow"], trend=200)
        hms = P0["htf"] * 60_000
        htf_gap = [None] * n
        htf_slope = [None] * n
        j = -1
        for i, t in enumerate(d["ts"]):
            while j + 1 < len(hd["ts"]) and hd["ts"][j + 1] + hms <= t:
                j += 1
            if j < 0 or not a[i]:
                continue
            ef, es = hi.ema_fast[j], hi.ema_slow[j]
            if ef is not None and es is not None:
                htf_gap[i] = abs(ef - es) / a[i]
                if j >= 4 and hi.ema_slow[j - 4] is not None:
                    htf_slope[i] = (es - hi.ema_slow[j - 4]) / (4 * a[i])

        atr_ma = _rolling_mean(f.atr, 30)
        atr_ratio = [(f.atr[i] / atr_ma[i]) if atr_ma[i] else None for i in range(n)]

        rows = []
        for i, s in enumerate(sig_raw):
            if not s or a[i] is None or f.ema_trend[i] is None:
                continue
            side = s
            rng = h[i] - l[i]
            prh = max(h[i - look:i])
            prl = min(l[i - look:i])
            cp_rel = ((c[i] - l[i]) / rng) if side == 1 else ((h[i] - c[i]) / rng) if rng else 0.5
            dt = datetime.fromtimestamp(d["ts"][i] / 1000, timezone.utc)
            # BTC context
            bi = ts_maps["BTCUSDT"].get(d["ts"][i])
            btc_align = 0
            rs30 = rs60 = None
            if bi is not None:
                bb = btc_bias_map.get(d["ts"][i], 0)
                btc_align = 1 if bb == side else (-1 if bb == -side else 0)
                for N, outname in ((30, "rs30"), (60, "rs60")):
                    if bi >= N and i >= N and a[i]:
                        pret = c[i] / c[i - N] - 1
                        bret = btc_close[bi] / btc_close[bi - N] - 1
                        val = ((pret - bret) * c[i] / a[i]) * side
                        if outname == "rs30":
                            rs30 = val
                        else:
                            rs60 = val
            ts = d["ts"][i]
            bc = cnt_bias.get(ts, 0)
            breadth = (sum_bias.get(ts, 0) / bc) if bc else 0.0
            fng = f.fng[i]
            rows.append({
                "i": i, "side": side, "ts": ts,
                "base": (abs(c[i] - f.ema_trend[i]) / a[i] >= 1.0
                         and dt.weekday() not in (0, 6)),
                "ema_d": abs(c[i] - f.ema_trend[i]) / a[i],
                "adx": f.adx[i] or 0.0, "hadx": f.htf_adx[i] or 0.0,
                "rsi": f.rsi[i] or 50.0,
                "rel_rsi": (f.rsi[i] if side == 1 else 100 - (f.rsi[i] or 50.0)),
                "rvol": f.rvol[i] or 0.0,
                "atr_pct": f.atr_pct[i] or 0.0,
                "atr_ratio": atr_ratio[i] if atr_ratio[i] is not None else 1.0,
                "body": abs(c[i] - o[i]) / a[i],
                "bo_dist": ((c[i] - prh) if side == 1 else (prl - c[i])) / a[i],
                "prange": (prh - prl) / a[i],
                "close_pos": cp_rel,
                "range_atr": rng / a[i],
                "trend_gap": (abs(f.ema_fast[i] - f.ema_slow[i]) / a[i]
                              if f.ema_fast[i] and f.ema_slow[i] else 0.0),
                "htf_gap": htf_gap[i] if htf_gap[i] is not None else 0.0,
                "htf_slope": htf_slope[i] if htf_slope[i] is not None else 0.0,
                "rs30": rs30, "rs60": rs60,
                "btc_align": btc_align, "breadth_side": breadth * side,
                "fng": fng if fng is not None else 50,
                "fng_side": (fng if side == 1 else 100 - fng) if fng is not None else 50,
                "hour": dt.hour, "dow": dt.weekday(),
            })
        r["rows"] = rows
    print(f"loaded {len(pairs)} pairs in {time.time()-t0:.1f}s; raw signals="
          f"{sum(len(raw[s]['rows']) for s in pairs)}", flush=True)
    return raw


def make_sigs(raw, pred):
    out = {}
    for sym, r in raw.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if not row["base"]:
                continue
            if pred is None or pred(row):
                sig[row["i"]] = row["side"]
        out[sym] = sig
    return out


def evaluate(raw, name, pred=None):
    cfg = B.make_cfg(P0)
    trs, alltr = {}, []
    for sym, r in raw.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and (pred is None or pred(row)):
                sig[row["i"]] = row["side"]
        tr = E.simulate(r["d2"], sig, cfg)
        trs[sym] = tr
        alltr.extend(tr)
    m = E.metrics(alltr, cfg, 1)
    ins = [t for t in alltr if t["ts"] < B.SPLIT_TS]
    oos = [t for t in alltr if t["ts"] >= B.SPLIT_TS]
    mi = E.metrics(ins, cfg, 1)
    mo = E.metrics(oos, cfg, 1)
    return {"name": name, "n": m["n"], "wr": m["wr"], "avgR": m["avg_R"],
            "pf": m["pf"], "sumR": m["avg_R"] * m["n"],
            "is_wr": mi["wr"], "is_R": mi["avg_R"], "is_n": mi["n"],
            "oos_wr": mo["wr"], "oos_R": mo["avg_R"], "oos_n": mo["n"]}


def build_candidates():
    C = []
    def add(name, pred):
        C.append((name, pred))

    # EMA distance bands
    for lo in (0.6, 0.8, 1.0, 1.1, 1.2, 1.4, 1.5):
        for hi in (None, 3.0, 4.0, 5.0, 6.0, 8.0):
            if hi is not None and hi <= lo:
                continue
            if lo == 1.0 and hi is None:
                continue
            def mk(lo=lo, hi=hi):
                return lambda r, lo=lo, hi=hi: r["ema_d"] >= lo and (hi is None or r["ema_d"] <= hi)
            add(f"ema_d>={lo}" + (f"<={hi}" if hi else ""), mk())
    # 4h ADX / trend maturity
    for t in (16, 18, 20, 22, 25, 28, 32, 36):
        add(f"hadx>={t}", lambda r, t=t: r["hadx"] >= t)
        add(f"hadx<={t}", lambda r, t=t: r["hadx"] <= t)
    for lo, hi in ((15, 30), (15, 35), (16, 28), (18, 35), (18, 28), (20, 35)):
        add(f"hadx {lo}-{hi}", lambda r, lo=lo, hi=hi: lo <= r["hadx"] <= hi)
    # 2h ADX
    for t in (18, 20, 22, 25, 28, 32, 35):
        add(f"adx>={t}", lambda r, t=t: r["adx"] >= t)
        add(f"adx<={t}", lambda r, t=t: r["adx"] <= t)
    # trend gaps (2h and 4h)
    for t in (0.2, 0.3, 0.4, 0.5, 0.7, 0.9):
        add(f"trend_gap>={t}", lambda r, t=t: r["trend_gap"] >= t)
    for t in (0.6, 0.9, 1.2, 1.5, 2.0):
        add(f"trend_gap<={t}", lambda r, t=t: r["trend_gap"] <= t)
    for lo, hi in ((0.2, 1.0), (0.3, 1.2), (0.3, 1.5), (0.4, 1.5), (0.5, 1.5)):
        add(f"trend_gap {lo}-{hi}", lambda r, lo=lo, hi=hi: lo <= r["trend_gap"] <= hi)
    for t in (0.2, 0.3, 0.5, 0.7, 0.9, 1.2):
        add(f"htf_gap>={t}", lambda r, t=t: r["htf_gap"] >= t)
    for t in (0.7, 1.0, 1.3, 1.6, 2.0):
        add(f"htf_gap<={t}", lambda r, t=t: r["htf_gap"] <= t)
    for t in (-0.05, 0.0, 0.05, 0.1):
        add(f"htf_slope>={t}", lambda r, t=t: r["htf_slope"] >= t)
    # volatility / compression
    for t in (0.008, 0.01, 0.012, 0.014, 0.018, 0.025):
        add(f"atr_pct>={t}", lambda r, t=t: r["atr_pct"] >= t)
        add(f"atr_pct<={t}", lambda r, t=t: r["atr_pct"] <= t)
    for t in (0.8, 0.9, 1.0, 1.1, 1.25, 1.5):
        add(f"atr_ratio>={t}", lambda r, t=t: r["atr_ratio"] >= t)
        add(f"atr_ratio<={t}", lambda r, t=t: r["atr_ratio"] <= t)
    for t in (1.5, 1.8, 2.0, 2.2, 2.5, 2.8, 3.2):
        add(f"prange>={t}", lambda r, t=t: r["prange"] >= t)
        add(f"prange<={t}", lambda r, t=t: r["prange"] <= t)
    for lo, hi in ((1.2, 2.2), (1.5, 2.5), (2.0, 3.0)):
        add(f"prange {lo}-{hi}", lambda r, lo=lo, hi=hi: lo <= r["prange"] <= hi)
    # volume, bar shape, breakout strength
    for t in (0.8, 1.0, 1.2, 1.5, 2.0):
        add(f"rvol>={t}", lambda r, t=t: r["rvol"] >= t)
    for t in (0.8, 1.0, 1.25, 1.5, 2.0, 3.0):
        add(f"rvol<={t}", lambda r, t=t: r["rvol"] <= t)
    for lo, hi in ((0.8, 1.5), (0.9, 1.3), (0.8, 1.3), (0.9, 1.5), (1.0, 1.5), (0.7, 1.2)):
        add(f"rvol_out {lo}-{hi}", lambda r, lo=lo, hi=hi: not (lo <= r["rvol"] < hi))
    for t in (0.5, 0.8, 1.0, 1.2, 1.5, 2.0):
        add(f"body>={t}", lambda r, t=t: r["body"] >= t)
    for t in (1.0, 1.5, 2.0, 2.5, 3.0):
        add(f"body<={t}", lambda r, t=t: r["body"] <= t)
    for t in (0.5, 0.6, 0.7, 0.8, 0.9):
        add(f"close_pos>={t}", lambda r, t=t: r["close_pos"] >= t)
    for t in (0.1, 0.2, 0.3, 0.5, 0.7, 1.0):
        add(f"bo_dist>={t}", lambda r, t=t: r["bo_dist"] >= t)
    for t in (0.6, 0.8, 1.0, 1.25, 1.5, 2.0):
        add(f"bo_dist<={t}", lambda r, t=t: r["bo_dist"] <= t)
    for t in (0.8, 1.0, 1.25, 1.5, 1.75, 2.0):
        add(f"range_atr>={t}", lambda r, t=t: r["range_atr"] >= t)
        add(f"range_atr<={t}", lambda r, t=t: r["range_atr"] <= t)
    # momentum / RSI side-relative
    for t in (45, 50, 55, 58, 60, 65, 70):
        add(f"rel_rsi>={t}", lambda r, t=t: r["rel_rsi"] >= t)
    for t in (60, 65, 70, 75, 80, 85):
        add(f"rel_rsi<={t}", lambda r, t=t: r["rel_rsi"] <= t)
    # FNG
    for lo, hi in ((20, 80), (25, 75), (30, 70), (15, 85)):
        add(f"fng_avoid {lo}-{hi}", lambda r, lo=lo, hi=hi: not (lo <= r["fng"] <= hi))
        add(f"fng_keep {lo}-{hi}", lambda r, lo=lo, hi=hi: lo <= r["fng"] <= hi)
    for t in (40, 45, 50, 55, 60):
        add(f"fng_side>={t}", lambda r, t=t: r["fng_side"] >= t)
        add(f"fng_side<={100-t}", lambda r, t=t: r["fng_side"] <= 100 - t)
    # BTC alignment / breadth / relative strength
    add("btc_align", lambda r: r["btc_align"] == 1)
    for t in (0.0, 0.1, 0.2, 0.3, 0.4):
        add(f"breadth_side>={t}", lambda r, t=t: r["breadth_side"] >= t)
        add(f"breadth_side<={-t}", lambda r, t=t: r["breadth_side"] <= -t)
    for t in (-0.5, 0.0, 0.5, 1.0):
        add(f"rs30>={t}", lambda r, t=t: r["rs30"] is not None and r["rs30"] >= t)
        add(f"rs60>={t}", lambda r, t=t: r["rs60"] is not None and r["rs60"] >= t)
    for t in (-1.0, -0.5, 0.0, 0.5):
        add(f"rs30<={t}", lambda r, t=t: r["rs30"] is not None and r["rs30"] <= t)
        add(f"rs60<={t}", lambda r, t=t: r["rs60"] is not None and r["rs60"] <= t)
    # sessions / days
    for lo, hi in ((0, 8), (8, 16), (12, 22), (13, 21), (0, 6), (22, 24)):
        add(f"hour {lo}-{hi}", lambda r, lo=lo, hi=hi: lo <= r["hour"] < hi)
        add(f"hour not {lo}-{hi}", lambda r, lo=lo, hi=hi: not (lo <= r["hour"] < hi))
    for d in (1, 2, 3, 4, 5):
        add(f"not_dow{d}", lambda r, d=d: r["dow"] != d)
    add("only_tue_thu", lambda r: r["dow"] in (1, 2, 3))
    # local 2h trend confirmation added on top of 4h cross
    add("side_long", lambda r: r["side"] == 1)
    add("side_short", lambda r: r["side"] == -1)
    return C


def task(idx):
    name, pred = CANDS[idx]
    try:
        return evaluate(RAW, name, pred)
    except Exception as e:
        return {"name": name, "error": f"{type(e).__name__}: {e}"}


RAW = None
CANDS = None


def main():
    global RAW, CANDS
    import pickle
    cache = os.path.join(HERE, "research_entry_cache.pkl")
    if os.path.exists(cache):
        t0 = time.time()
        with open(cache, "rb") as fh:
            RAW = pickle.load(fh)
        print(f"loaded cache in {time.time()-t0:.1f}s", flush=True)
    else:
        RAW = load()
        small = {sym: {"d2": r["d2"], "rows": r["rows"]} for sym, r in RAW.items()}
        with open(cache, "wb") as fh:
            pickle.dump(small, fh, protocol=4)
        RAW = small
    base = evaluate(RAW, "baseline")
    print("baseline:", {k: (round(v, 3) if isinstance(v, float) else v)
                        for k, v in base.items()}, flush=True)
    CANDS = build_candidates()
    print(f"candidates: {len(CANDS)}", flush=True)
    t0 = time.time()
    ctx = get_context("fork")
    with ctx.Pool(4) as pool:
        rows = pool.map(task, list(range(len(CANDS))), chunksize=4)
    print(f"done in {time.time()-t0:.1f}s", flush=True)
    rows = [r for r in rows if "error" not in r]
    json.dump({"baseline": base, "rows": rows},
              open(os.path.join(HERE, "research_entry.json"), "w"), indent=1)

    def show(title, arr, limit=30):
        print(f"\n=== {title} ===")
        print(f"{'variant':<28}{'n':>5} {'WR':>6} {'avgR':>7} {'PF':>5} {'sumR':>7} | "
              f"{'IS_WR':>6} {'IS_R':>7} | {'OOS_WR':>6} {'OOS_R':>7} {'OOS_n':>5}")
        for r in arr[:limit]:
            print(f"{r['name']:<28}{r['n']:>5} {r['wr']:>5.1f}% {r['avgR']:>+7.3f} {r['pf']:>5.2f} "
                  f"{r['sumR']:>+7.0f} | {r['is_wr']:>5.1f}% {r['is_R']:>+7.3f} | "
                  f"{r['oos_wr']:>5.1f}% {r['oos_R']:>+7.3f} {r['oos_n']:>5}")

    both = [r for r in rows if r["wr"] > base["wr"] + 0.2 and r["avgR"] > base["avgR"]]
    both_oos = [r for r in both if r["oos_wr"] > base["oos_wr"] and r["oos_R"] > base["oos_R"]]
    show("WR AND avgR above baseline (full), top by WR", sorted(both, key=lambda r: -r["wr"]))
    show("...also OOS WR and OOS avgR above baseline, top by avgR",
         sorted(both_oos, key=lambda r: -r["avgR"]))
    show("highest WR variants", sorted(rows, key=lambda r: -r["wr"]), 25)
    show("highest avgR variants", sorted(rows, key=lambda r: -r["avgR"]), 25)
    show("highest sumR variants", sorted(rows, key=lambda r: -r["sumR"]), 25)


if __name__ == "__main__":
    main()
