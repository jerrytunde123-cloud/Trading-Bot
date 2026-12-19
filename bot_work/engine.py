"""
Backtest engine for the Bybit BTCUSDT 15m strategy.

- Signals are evaluated on CLOSED candles (no repainting).
- Entry at the OPEN of the next candle (realistic for an alert bot).
- SL/TP checked intrabar using high/low; if both hit in one candle -> SL (conservative).
- Taker fees + slippage included.
- Train/validation split to avoid overfitting.
"""
import csv
import math
import sys
from dataclasses import dataclass, field


# ---------------- data ----------------
def load_csv(path):
    rows = []
    with open(path) as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            rows.append((int(row[0]), float(row[1]), float(row[2]),
                         float(row[3]), float(row[4]), float(row[5])))
    rows.sort(key=lambda x: x[0])
    return {
        "ts": [x[0] for x in rows],
        "o": [x[1] for x in rows],
        "h": [x[2] for x in rows],
        "l": [x[3] for x in rows],
        "c": [x[4] for x in rows],
        "v": [x[5] for x in rows],
    }


# ---------------- indicators ----------------
def ema_series(x, p):
    out = [None] * len(x)
    if len(x) < p:
        return out
    seed = sum(x[:p]) / p
    out[p - 1] = seed
    k = 2.0 / (p + 1)
    prev = seed
    for i in range(p, len(x)):
        prev = (x[i] - prev) * k + prev
        out[i] = prev
    return out


def rsi_wilder(c, p=14):
    out = [None] * len(c)
    if len(c) <= p:
        return out
    g = l = 0.0
    for i in range(1, p + 1):
        d = c[i] - c[i - 1]
        if d > 0:
            g += d
        else:
            l -= d
    ag, al = g / p, l / p
    out[p] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(p + 1, len(c)):
        d = c[i] - c[i - 1]
        gain = d if d > 0 else 0.0
        loss = -d if d < 0 else 0.0
        ag = (ag * (p - 1) + gain) / p
        al = (al * (p - 1) + loss) / p
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def true_range(h, l, c):
    tr = [None] * len(c)
    tr[0] = h[0] - l[0]
    for i in range(1, len(c)):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    return tr


def atr_series(h, l, c, p=14):
    tr = true_range(h, l, c)
    out = [None] * len(c)
    if len(c) <= p:
        return out
    s = sum(tr[1:p + 1]) / p
    out[p] = s
    for i in range(p + 1, len(c)):
        s = (s * (p - 1) + tr[i]) / p
        out[i] = s
    return out


def adx_series(h, l, c, p=14):
    n = len(c)
    out = [None] * n
    if n < 2 * p + 2:
        return out
    tr = true_range(h, l, c)
    pdm = [0.0] * n
    ndm = [0.0] * n
    for i in range(1, n):
        up = h[i] - h[i - 1]
        dn = l[i - 1] - l[i]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        ndm[i] = dn if (dn > up and dn > 0) else 0.0

    def wilder(x, start):
        s = sum(x[start:start + p])
        yield start + p - 1, s
        for i in range(start + p, n):
            s = s - s / p + x[i]
            yield i, s

    # smoothed sums indexed by ending bar
    trs = [None] * n
    pds = [None] * n
    nds = [None] * n
    for i, s in wilder(tr, 1):
        trs[i] = s
    for i, s in wilder(pdm, 1):
        pds[i] = s
    for i, s in wilder(ndm, 1):
        nds[i] = s

    dx = [None] * n
    for i in range(n):
        if trs[i] and pds[i] is not None and nds[i] is not None:
            pdi = 100 * pds[i] / trs[i]
            ndi = 100 * nds[i] / trs[i]
            if pdi + ndi > 0:
                dx[i] = 100 * abs(pdi - ndi) / (pdi + ndi)
    # ADX = Wilder average of DX
    start = next((i for i in range(n) if dx[i] is not None), None)
    if start is None or start + p >= n:
        return out
    s = sum(dx[start:start + p]) / p
    out[start + p - 1] = s
    for i in range(start + p, n):
        s = (s * (p - 1) + dx[i]) / p
        out[i] = s
    return out


# ---------------- original bot logic (faithful) ----------------
def _ema_last(x, p):
    if len(x) < p:
        return 0.0
    seed = sum(x[:p]) / p
    k = 2.0 / (p + 1)
    e = seed
    for val in x[p:]:
        e = (val - e) * k + e
    return e


def _rsi_simple_last(x, p=14):
    if len(x) < p + 1:
        return 50.0
    g = l = 0.0
    for i in range(1, p + 1):
        d = x[i] - x[i - 1]
        if d > 0:
            g += d
        else:
            l -= d
    if l == 0:
        return 100.0
    rs = (g / p) / (l / p)
    return 100 - 100 / (1 + rs)


def original_signals(d, window=100, vol_mult=1.5):
    c, v = d["c"], d["v"]
    sig = [None] * len(c)
    for i in range(window, len(c)):
        C = c[i - window + 1:i + 1]
        prev = C[:-1]
        ef, es = _ema_last(C, 12), _ema_last(C, 26)
        efp, esp = _ema_last(prev, 12), _ema_last(prev, 26)
        rsi = _rsi_simple_last(C, 14)
        avgv = sum(v[i - 20:i]) / 20
        hi = v[i] > avgv * vol_mult
        if efp <= esp and ef > es and rsi > 50 and hi:
            sig[i] = 1
        elif efp >= esp and ef < es and rsi < 50 and hi:
            sig[i] = -1
    return sig


# ---------------- improved signal generators ----------------
@dataclass
class Ind:
    ema_fast: list
    ema_slow: list
    ema_trend: list
    rsi: list
    atr: list
    adx: list
    vol_ma: list


def precompute(d, fast=12, slow=26, trend=200, rsi_p=14, atr_p=14, adx_p=14, vol_p=20):
    c, v = d["c"], d["v"]
    vol_ma = [None] * len(v)
    run = 0.0
    for i in range(len(v)):
        run += v[i]
        if i >= vol_p:
            run -= v[i - vol_p]
        if i >= vol_p - 1:
            vol_ma[i] = run / vol_p
    return Ind(
        ema_series(c, fast),
        ema_series(c, slow),
        ema_series(c, trend),
        rsi_wilder(c, rsi_p),
        atr_series(d["h"], d["l"], c, atr_p),
        adx_series(d["h"], d["l"], c, adx_p),
        vol_ma,
    )


def cross_signals(ind: Ind, d, vol_mult=1.5, rsi_long=50, rsi_short=50,
                  use_trend=False, trend_mode="close", adx_min=0,
                  rsi_max=100, rsi_min=0):
    c, v = d["c"], d["v"]
    sig = [None] * len(c)
    ef, es, et = ind.ema_fast, ind.ema_slow, ind.ema_trend
    for i in range(2, len(c)):
        if None in (ef[i], es[i], ef[i - 1], es[i - 1], ind.rsi[i], ind.atr[i]):
            continue
        if use_trend:
            if et[i] is None:
                continue
        if adx_min and (ind.adx[i] is None or ind.adx[i] < adx_min):
            continue
        hi_vol = ind.vol_ma[i] is not None and v[i] > ind.vol_ma[i] * vol_mult
        if not hi_vol:
            continue
        long_ok = ef[i - 1] <= es[i - 1] and ef[i] > es[i] and ind.rsi[i] > rsi_long
        short_ok = ef[i - 1] >= es[i - 1] and ef[i] < es[i] and ind.rsi[i] < rsi_short
        if use_trend:
            up = c[i] > et[i] if trend_mode == "close" else ef[i] > et[i]
            long_ok = long_ok and up
            short_ok = short_ok and (not up)
        if long_ok and ind.rsi[i] <= rsi_max:
            sig[i] = 1
        elif short_ok and ind.rsi[i] >= rsi_min:
            sig[i] = -1
    return sig


def combo_signals(ind: Ind, d, vol_mult=1.2, use_trend=True, lookback=20):
    """Shipped live combo: EMA cross with volume, else volume-free Donchian."""
    ema = cross_signals(ind, d, vol_mult, use_trend=use_trend)
    don = donchian_signals(ind, d, lookback=lookback, use_trend=use_trend,
                           vol_mult=0.0)
    return [a if a else (b if b else None) for a, b in zip(ema, don)]


def pivot_flags(h, l, p=3):
    """Confirmed swing highs/lows. A pivot at i is only known at i+p."""
    n = len(h)
    ph = [False] * n
    pl = [False] * n
    for i in range(p, n - p):
        hi, lo = h[i], l[i]
        is_h = is_l = True
        for k in range(i - p, i + p + 1):
            if k == i:
                continue
            if h[k] >= hi:
                is_h = False
            if l[k] <= lo:
                is_l = False
        ph[i] = is_h
        pl[i] = is_l
    return ph, pl


def trendline_signals(ind, d, pivot=3, min_sep=5, max_sep=80, max_age=60,
                      tol_atr=0.3, filter_mode="ema", require_reject=True):
    """Diagonal trendline touch/rejection.

    Resistance = line through the last two confirmed swing highs.
    Support    = line through the last two confirmed swing lows.
    A short fires when price touches a valid resistance line and closes below
    it; a long fires on the mirror at support. No look-ahead: pivots are only
    used p bars after they form.
    """
    c, o, h, l = d["c"], d["o"], d["h"], d["l"]
    n = len(c)
    ph, pl = pivot_flags(h, l, pivot)
    sig = [None] * n
    hp, lp = [], []
    for j in range(n):
        k = j - pivot
        if k >= 0:
            if ph[k]:
                hp.append(k)
            if pl[k]:
                lp.append(k)
        a = ind.atr[j]
        et = ind.ema_trend[j]
        if a is None:
            continue
        tol = tol_atr * a

        if len(hp) >= 2:
            i1, i2 = hp[-2], hp[-1]
            if min_sep <= i2 - i1 <= max_sep and j - i2 <= max_age:
                y1, y2 = h[i1], h[i2]
                slope = (y2 - y1) / (i2 - i1)
                R = y2 + slope * (j - i2)
                ok = True
                for q in range(i2 + 1, j):
                    if h[q] > y2 + slope * (q - i2) + tol:
                        ok = False
                        break
                if ok:
                    touch = h[j] >= R - tol and c[j] < R
                    if require_reject:
                        touch = touch and c[j] < o[j]
                    trend_ok = True
                    if filter_mode == "ema":
                        trend_ok = et is not None and c[j] < et
                    elif filter_mode == "slope":
                        trend_ok = slope < 0
                    if touch and trend_ok:
                        sig[j] = -1

        if sig[j] is None and len(lp) >= 2:
            i1, i2 = lp[-2], lp[-1]
            if min_sep <= i2 - i1 <= max_sep and j - i2 <= max_age:
                y1, y2 = l[i1], l[i2]
                slope = (y2 - y1) / (i2 - i1)
                S = y2 + slope * (j - i2)
                ok = True
                for q in range(i2 + 1, j):
                    if l[q] < y2 + slope * (q - i2) - tol:
                        ok = False
                        break
                if ok:
                    touch = l[j] <= S + tol and c[j] > S
                    if require_reject:
                        touch = touch and c[j] > o[j]
                    trend_ok = True
                    if filter_mode == "ema":
                        trend_ok = et is not None and c[j] > et
                    elif filter_mode == "slope":
                        trend_ok = slope > 0
                    if touch and trend_ok:
                        sig[j] = 1
    return sig


def sr_touch_signals(ind, d, pivot=3, tol_atr=0.3, filter_mode="ema",
                     max_age=150, require_reject=True):
    """Horizontal support/resistance touch/rejection at the latest swing."""
    c, o, h, l = d["c"], d["o"], d["h"], d["l"]
    n = len(c)
    ph, pl = pivot_flags(h, l, pivot)
    sig = [None] * n
    hi_idx = lo_idx = None
    for j in range(n):
        k = j - pivot
        if k >= 0:
            if ph[k]:
                hi_idx = k
            if pl[k]:
                lo_idx = k
        a = ind.atr[j]
        et = ind.ema_trend[j]
        if a is None:
            continue
        tol = tol_atr * a

        if hi_idx is not None and j - hi_idx <= max_age:
            level = h[hi_idx]
            if h[j] >= level - tol and c[j] < level:
                rej = (c[j] < o[j]) if require_reject else True
                tr = True if filter_mode != "ema" else (et is not None and c[j] < et)
                if rej and tr:
                    sig[j] = -1

        if sig[j] is None and lo_idx is not None and j - lo_idx <= max_age:
            level = l[lo_idx]
            if l[j] <= level + tol and c[j] > level:
                rej = (c[j] > o[j]) if require_reject else True
                tr = True if filter_mode != "ema" else (et is not None and c[j] > et)
                if rej and tr:
                    sig[j] = 1
    return sig


def touch_signals(ind, d, use_trend=True, sr_pivot=3, sr_tol=0.5,
                  sr_max_age=60, sr_reject=False, tl_pivot=5, tl_tol=0.2,
                  tl_max_age=60):
    """Pure trendline trading: horizontal S/R touch, then diagonal trendline."""
    filt = "ema" if use_trend else "none"
    sr = sr_touch_signals(ind, d, pivot=sr_pivot, tol_atr=sr_tol,
                          filter_mode=filt, max_age=sr_max_age,
                          require_reject=sr_reject)
    tl = trendline_signals(ind, d, pivot=tl_pivot, tol_atr=tl_tol,
                           filter_mode=filt, max_age=tl_max_age)
    return [a if a else (b if b else None) for a, b in zip(sr, tl)]


def lines_signals(ind, d, vol_mult=1.2, use_trend=True, lookback=20,
                  sr_pivot=3, sr_tol=0.5, sr_max_age=60, sr_reject=False,
                  tl_pivot=5, tl_tol=0.2, tl_max_age=60):
    """Shipped 'lines' mode: combo, then S/R touch, then diagonal trendline."""
    combo = combo_signals(ind, d, vol_mult, use_trend, lookback)
    filt = "ema" if use_trend else "none"
    sr = sr_touch_signals(ind, d, pivot=sr_pivot, tol_atr=sr_tol,
                          filter_mode=filt, max_age=sr_max_age,
                          require_reject=sr_reject)
    tl = trendline_signals(ind, d, pivot=tl_pivot, tol_atr=tl_tol,
                           filter_mode=filt, max_age=tl_max_age)
    return [a if a else (b if b else (c if c else None))
            for a, b, c in zip(combo, sr, tl)]


def donchian_signals(ind: Ind, d, lookback=20, use_trend=True, vol_mult=0.0,
                     adx_min=0):
    c, h, l, v = d["c"], d["h"], d["l"], d["v"]
    sig = [None] * len(c)
    for i in range(lookback + 1, len(c)):
        if None in (ind.atr[i], ind.ema_trend[i]):
            continue
        if adx_min and (ind.adx[i] is None or ind.adx[i] < adx_min):
            continue
        if vol_mult and (ind.vol_ma[i] is None or v[i] <= ind.vol_ma[i] * vol_mult):
            continue
        up = c[i] > ind.ema_trend[i]
        hh = max(h[i - lookback:i])
        ll = min(l[i - lookback:i])
        phh = max(h[i - lookback - 1:i - 1])
        pll = min(l[i - lookback - 1:i - 1])
        if c[i] > hh and c[i - 1] <= phh and (not use_trend or up):
            sig[i] = 1
        elif c[i] < ll and c[i - 1] >= pll and (not use_trend or not up):
            sig[i] = -1
    return sig


# ---------------- extra strategy families ----------------
def sma_series(x, p):
    out = [None] * len(x)
    run = 0.0
    for i in range(len(x)):
        run += x[i]
        if i >= p:
            run -= x[i - p]
        if i >= p - 1:
            out[i] = run / p
    return out


def supertrend_series(h, l, c, p=10, mult=3.0):
    n = len(c)
    atr = atr_series(h, l, c, p)
    trend = [None] * n
    line = [None] * n
    fu = [None] * n
    fl = [None] * n
    for i in range(p, n):
        if atr[i] is None:
            continue
        hl2 = (h[i] + l[i]) / 2
        up = hl2 + mult * atr[i]
        lo = hl2 - mult * atr[i]
        if i == p or fu[i - 1] is None:
            fu[i], fl[i] = up, lo
            trend[i] = 1 if c[i] > hl2 else -1
        else:
            fu[i] = up if (up < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
            fl[i] = lo if (lo > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
            if trend[i - 1] == 1:
                trend[i] = -1 if c[i] < fl[i] else 1
            else:
                trend[i] = 1 if c[i] > fu[i] else -1
        line[i] = fl[i] if trend[i] == 1 else fu[i]
    return trend, line


def supertrend_signals(ind, d, vol_mult=0.0, use_trend=True, adx_min=0):
    trend, _ = supertrend_series(d["h"], d["l"], d["c"], 10, 3.0)
    c, v = d["c"], d["v"]
    sig = [None] * len(c)
    for i in range(2, len(c)):
        if trend[i] is None or trend[i - 1] is None:
            continue
        if adx_min and (ind.adx[i] is None or ind.adx[i] < adx_min):
            continue
        if use_trend and ind.ema_trend[i] is None:
            continue
        if vol_mult and (ind.vol_ma[i] is None or v[i] <= ind.vol_ma[i] * vol_mult):
            continue
        up = c[i] > ind.ema_trend[i] if use_trend else True
        if trend[i] == 1 and trend[i - 1] == -1 and up:
            sig[i] = 1
        elif trend[i] == -1 and trend[i - 1] == 1 and (not use_trend or not up):
            sig[i] = -1
    return sig


def rsi_pullback_signals(ind, d, lower=35, upper=65, vol_mult=0.0,
                         use_trend=True):
    c, v = d["c"], d["v"]
    rsi, ef, es, et = ind.rsi, ind.ema_fast, ind.ema_slow, ind.ema_trend
    sig = [None] * len(c)
    for i in range(2, len(c)):
        if None in (rsi[i], rsi[i - 1], ef[i], es[i]):
            continue
        if use_trend and (et[i] is None):
            continue
        if vol_mult and (ind.vol_ma[i] is None or v[i] <= ind.vol_ma[i] * vol_mult):
            continue
        up = (c[i] > et[i] and ef[i] > es[i]) if use_trend else True
        down = (c[i] < et[i] and ef[i] < es[i]) if use_trend else True
        if up and rsi[i - 1] < lower <= rsi[i]:
            sig[i] = 1
        elif down and rsi[i - 1] > upper >= rsi[i]:
            sig[i] = -1
    return sig


def breakout_retest_signals(ind, d, lookback=20, retest_bars=10, tol=0.003,
                            invalid=0.02, vol_mult=0.0, use_trend=True,
                            adx_min=0):
    """Donchian breakout, then enter on the first successful retest of the level."""
    c, h, l, o, v = d["c"], d["h"], d["l"], d["o"], d["v"]
    n = len(c)
    sig = [None] * n
    setup = None  # (side, level, expiry)
    for i in range(lookback + 1, n):
        if setup:
            side, level, expiry = setup
            if i > expiry:
                setup = None
            else:
                if side == 1:
                    if c[i] < level * (1 - invalid):
                        setup = None
                    elif l[i] <= level * (1 + tol) and c[i] > level and c[i] > o[i]:
                        up = (c[i] > ind.ema_trend[i]) if use_trend else True
                        okv = (not vol_mult or (ind.vol_ma[i] and v[i] > ind.vol_ma[i] * vol_mult))
                        okadx = (not adx_min or (ind.adx[i] and ind.adx[i] >= adx_min))
                        if up and okv and okadx:
                            sig[i] = 1
                            setup = None
                else:
                    if c[i] > level * (1 + invalid):
                        setup = None
                    elif h[i] >= level * (1 - tol) and c[i] < level and c[i] < o[i]:
                        up = (c[i] > ind.ema_trend[i]) if use_trend else True
                        okv = (not vol_mult or (ind.vol_ma[i] and v[i] > ind.vol_ma[i] * vol_mult))
                        okadx = (not adx_min or (ind.adx[i] and ind.adx[i] >= adx_min))
                        if (not use_trend or not up) and okv and okadx:
                            sig[i] = -1
                            setup = None
        if setup is None:
            if ind.ema_trend[i] is None:
                continue
            up = (c[i] > ind.ema_trend[i]) if use_trend else True
            if adx_min and (ind.adx[i] is None or ind.adx[i] < adx_min):
                continue
            okv = (not vol_mult or (ind.vol_ma[i] and v[i] > ind.vol_ma[i] * vol_mult))
            if not okv:
                continue
            hh = max(h[i - lookback:i])
            ll = min(l[i - lookback:i])
            if c[i] > hh and up:
                setup = (1, hh, i + retest_bars)
            elif c[i] < ll and (not use_trend or not up):
                setup = (-1, ll, i + retest_bars)
    return sig


def engulfing_signals(ind, d, use_trend=True, vol_mult=0.0, near_ema=50):
    c, h, l, o, v = d["c"], d["h"], d["l"], d["o"], d["v"]
    n = len(c)
    sig = [None] * n
    ema = ind.ema_fast if near_ema == 12 else (ind.ema_slow if near_ema == 26 else ind.ema_trend)
    for i in range(1, n):
        if ema[i] is None or ind.atr[i] is None:
            continue
        if vol_mult and (ind.vol_ma[i] is None or v[i] <= ind.vol_ma[i] * vol_mult):
            continue
        body = abs(c[i] - o[i])
        pbody = abs(c[i - 1] - o[i - 1])
        if body < pbody:
            continue
        bull = c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1]
        bear = c[i] < o[i] and c[i - 1] > o[i - 1] and c[i] <= o[i - 1] and o[i] >= c[i - 1]
        if use_trend and ind.ema_trend[i] is None:
            continue
        up = c[i] > ind.ema_trend[i] if use_trend else True
        near = abs(c[i] - ema[i]) < 1.5 * ind.atr[i]
        if bull and up and near:
            sig[i] = 1
        elif bear and (not use_trend or not up) and near:
            sig[i] = -1
    return sig


def pinbar_signals(ind, d, use_trend=True, vol_mult=0.0, wick=2.0):
    c, h, l, o, v = d["c"], d["h"], d["l"], d["o"], d["v"]
    n = len(c)
    sig = [None] * n
    for i in range(1, n):
        if ind.ema_trend[i] is None or ind.atr[i] is None:
            continue
        if vol_mult and (ind.vol_ma[i] is None or v[i] <= ind.vol_ma[i] * vol_mult):
            continue
        body = abs(c[i] - o[i])
        upw = h[i] - max(o[i], c[i])
        dnw = min(o[i], c[i]) - l[i]
        near = min(abs(l[i] - ind.ema_slow[i]), abs(l[i] - ind.ema_trend[i])) < 1.0 * ind.atr[i]
        up = c[i] > ind.ema_trend[i] if use_trend else True
        if dnw > wick * max(body, 1e-9) and upw < body and near and up:
            sig[i] = 1
        elif upw > wick * max(body, 1e-9) and dnw < body and near and (not use_trend or not up):
            sig[i] = -1
    return sig


def bollinger_signals(ind, d, period=20, mult=2.0, rsi_lo=35, rsi_hi=65,
                      use_trend=True):
    c = d["c"]
    n = len(c)
    mid = sma_series(c, period)
    sd = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        var = sum((c[j] - m) ** 2 for j in range(i - period + 1, i + 1)) / period
        sd[i] = var ** 0.5
    sig = [None] * n
    for i in range(period, n):
        if None in (mid[i], sd[i], mid[i - 1], sd[i - 1], ind.rsi[i]):
            continue
        lo, hi = mid[i] - mult * sd[i], mid[i] + mult * sd[i]
        plo, phi = mid[i - 1] - mult * sd[i - 1], mid[i - 1] + mult * sd[i - 1]
        if use_trend and ind.ema_trend[i] is None:
            continue
        up = c[i] > ind.ema_trend[i] if use_trend else True
        if up and c[i - 1] >= plo and c[i] < lo and ind.rsi[i] < rsi_lo:
            sig[i] = 1
        elif (not use_trend or not up) and c[i - 1] <= phi and c[i] > hi and ind.rsi[i] > rsi_hi:
            sig[i] = -1
    return sig


# ---------------- simulation ----------------
@dataclass
class Cfg:
    sl_mode: str = "fixed"        # fixed | atr
    sl_pct: float = 0.015
    rr: float = 2.0
    atr_mult: float = 2.0
    trail_atr: float = 0.0        # >0 => ATR trailing stop distance
    be_at: float = 0.0            # move SL to entry after this fraction of TP
    partial_at: float = 0.0       # take partial profit at this fraction of TP
    partial_frac: float = 0.5     # fraction closed at partial
    be_buffer: float = 0.0012     # cover round-trip fees at break-even
    timeout_bars: int = 0         # 0 = no timeout
    early_exit_bars: int = 0      # 0 = disabled; cut slow trades after N bars
    early_exit_if_mfe_below: float = -1.0  # cut if MFE (R) still below this
    fee: float = 0.0006           # per side (taker 0.055% + slip)
    risk_frac: float = 0.01
    max_leverage: float = 1.0
    single_position: bool = True
    allow_overlap: bool = False
    one_per_bar: bool = True


def simulate(d, sig, cfg: Cfg):
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    trades = []
    i = 0
    open_until = -1
    while i < n - 1:
        s = sig[i]
        if s is None:
            i += 1
            continue
        if cfg.single_position and i <= open_until:
            i += 1
            continue
        entry = o[i + 1]
        if cfg.sl_mode == "atr":
            atr = None
            # ATR at signal bar is passed via d['_atr'] when needed
            atr = d.get("_atr", [None] * n)[i]
            if atr is None:
                i += 1
                continue
            risk = cfg.atr_mult * atr
            sl = entry - s * risk
            tp = entry + s * cfg.rr * risk
        else:
            risk = entry * cfg.sl_pct
            sl = entry - s * risk
            tp = entry + s * cfg.rr * risk
        sl_dist_pct = abs(entry - sl) / entry
        exit_price = None
        reason = None
        bars = 0
        stop = sl
        be_level = None
        tp_dist = abs(tp - entry)
        remaining = 1.0
        realized = 0.0
        partial_done = False
        mfe_r = 0.0
        for j in range(i + 1, n):
            bars += 1
            # 1) stop first (worst case if both stop and target touched)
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
            # 2) partial profit at half target, then move stop to break-even
            if (cfg.partial_at and not partial_done and tp_dist
                    and ((s == 1 and h[j] >= entry + cfg.partial_at * tp_dist)
                         or (s == -1 and l[j] <= entry - cfg.partial_at * tp_dist))):
                pprice = entry + s * cfg.partial_at * tp_dist
                realized += cfg.partial_frac * ((pprice / entry - 1) * s)
                remaining *= (1 - cfg.partial_frac)
                partial_done = True
                be_level = entry * (1 + s * cfg.be_buffer)
                stop = max(stop, be_level) if s == 1 else min(stop, be_level)
            # 3) full target on the remainder
            if tp and ((s == 1 and h[j] >= tp) or (s == -1 and l[j] <= tp)):
                exit_price = tp
                gross = realized + remaining * ((tp / entry - 1) * s)
                reason = "TP"
                break
            # 4) optional break-even / trailing on the remainder
            if s == 1:
                if cfg.be_at and be_level is None and tp_dist and h[j] >= entry + cfg.be_at * tp_dist:
                    be_level = entry * (1 + cfg.be_buffer)
                    stop = max(stop, be_level)
                if cfg.trail_atr and d.get("_atr2"):
                    a = d["_atr2"][j]
                    if a:
                        stop = max(stop, h[j] - cfg.trail_atr * a)
            else:
                if cfg.be_at and be_level is None and tp_dist and l[j] <= entry - cfg.be_at * tp_dist:
                    be_level = entry * (1 - cfg.be_buffer)
                    stop = min(stop, be_level)
                if cfg.trail_atr and d.get("_atr2"):
                    a = d["_atr2"][j]
                    if a:
                        stop = min(stop, l[j] + cfg.trail_atr * a)
            # 5) cut slow trades that have not reached the MFE threshold
            if s == 1:
                mfe_r = max(mfe_r, (h[j] - entry) / risk)
            else:
                mfe_r = max(mfe_r, (entry - l[j]) / risk)
            if (cfg.early_exit_bars and bars >= cfg.early_exit_bars
                    and mfe_r < cfg.early_exit_if_mfe_below):
                exit_price = c[j]
                gross = realized + remaining * ((exit_price / entry - 1) * s)
                reason = "EARLY"
                break
            if cfg.timeout_bars and bars >= cfg.timeout_bars:
                exit_price = c[j]
                gross = realized + remaining * ((exit_price / entry - 1) * s)
                reason = "TIME"
                break
        if exit_price is None:
            j = n - 1
            exit_price = c[j]
            gross = realized + remaining * ((exit_price / entry - 1) * s)
            reason = "EOD"
        net = gross - 2 * cfg.fee
        r_mult = net / sl_dist_pct if sl_dist_pct else 0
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


def metrics(trades, cfg: Cfg, years):
    if not trades:
        return {"n": 0}
    wins = [t for t in trades if t["net"] > 0]
    losses = [t for t in trades if t["net"] <= 0]
    gp = sum(t["net"] for t in wins)
    gl = -sum(t["net"] for t in losses)
    equity = 10000.0
    peak = equity
    mdd = 0.0
    rs = []
    for t in trades:
        notional = equity * cfg.risk_frac / t["sl_dist_pct"]
        notional = min(notional, equity * cfg.max_leverage)
        pnl = notional * t["net"]
        equity += pnl
        peak = max(peak, equity)
        mdd = max(mdd, (peak - equity) / peak)
        rs.append(t["R"])
    n = len(trades)
    return {
        "n": n,
        "wr": len(wins) / n * 100,
        "avg_R": sum(rs) / n,
        "pf": (gp / gl) if gl > 0 else float("inf"),
        "avg_net_pct": sum(t["net"] for t in trades) / n * 100,
        "ret_pct": (equity / 10000 - 1) * 100,
        "maxdd_pct": mdd * 100,
        "trades_per_year": n / years if years > 0 else 0,
        "avg_bars": sum(t["bars"] for t in trades) / n,
        "tp": sum(1 for t in trades if t["reason"] == "TP"),
        "sl": sum(1 for t in trades if t["reason"] in ("SL", "TRAIL")),
        "be": sum(1 for t in trades if t["reason"] == "BE"),
        "partial": sum(1 for t in trades if t.get("partial")),
        "time": sum(1 for t in trades if t["reason"] in ("TIME", "EOD")),
    }


def fmt(m, label=""):
    if not m or m.get("n", 0) == 0:
        return f"{label:<42} no trades"
    return (f"{label:<42} n={m['n']:>5} wr={m['wr']:5.1f}% "
            f"avgR={m['avg_R']:+.3f} PF={m['pf']:.2f} "
            f"ret={m['ret_pct']:+8.1f}% dd={m['maxdd_pct']:5.1f}% "
            f"tpy={m['trades_per_year']:5.0f} hold={m['avg_bars']:4.0f}")


def split_sig(sig, a, b):
    return sig[:a] + [None] * (len(sig) - a) if b is None else [None] * a + sig[a:b] + [None] * (len(sig) - b)
