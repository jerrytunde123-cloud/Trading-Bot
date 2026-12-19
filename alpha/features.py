"""Feature engineering for the alpha intraday bot.

Everything here is causal: a bar's features use only data available at that
bar's close. Higher-timeframe (HTF) values are only used once that HTF bar has
fully closed, so there is no look-ahead.
"""
import csv
import os
import sys
from datetime import datetime, timezone

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HOME, "bot_work"))

import engine as E                      # validated execution/metrics only
from analyze import resample

DATA_DIR = os.path.join(HOME, "bot_work", "data")
FNG_FILE = os.path.join(HOME, "alpha", "fng.csv")
PAIRS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
         "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "LTCUSDT"]


# ----------------------------------------------------------------- data
def load_pair(symbol, tf_min):
    """Load a pair and resample to tf_min. Returns dict of lists."""
    path = os.path.join(DATA_DIR, f"{symbol}_15m.csv")
    d = E.load_csv(path)
    if tf_min != 15:
        d = resample(d, tf_min)
    return d


def available_pairs(min_rows=100000):
    out = []
    for s in PAIRS:
        p = os.path.join(DATA_DIR, f"{s}_15m.csv")
        if not os.path.exists(p):
            continue
        try:
            n = sum(1 for _ in open(p)) - 1
        except OSError:
            continue
        if n >= min_rows:
            out.append(s)
    return out


# ----------------------------------------------------------- sentiment
_FNG_CACHE = None


def load_fng():
    global _FNG_CACHE
    if _FNG_CACHE is not None:
        return _FNG_CACHE
    rows = []
    with open(FNG_FILE) as f:
        r = csv.reader(f)
        next(r, None)
        for row in r:
            try:
                rows.append((int(row[0]), int(row[1]), row[2]))
            except (ValueError, IndexError):
                pass
    rows.sort()
    _FNG_CACHE = rows
    return rows


def fng_aligned(ts_list):
    """Daily Fear & Greed value known at each bar (no look-ahead)."""
    rows = load_fng()
    out = [None] * len(ts_list)
    j = 0
    cur = None
    for i, t in enumerate(ts_list):
        while j < len(rows) and rows[j][0] <= t:
            cur = rows[j][1]
            j += 1
        out[i] = cur
    return out


# ------------------------------------------------------------ features
class Feat:
    __slots__ = ("ind", "atr", "rsi", "adx", "vol_ma", "rvol", "atr_pct",
                 "ema_fast", "ema_slow", "ema_trend", "htf_bias", "htf_adx",
                 "htf_ema", "fng", "close")

    def __init__(self):
        self.ind = None
        self.atr = self.rsi = self.adx = self.vol_ma = None
        self.rvol = self.atr_pct = None
        self.ema_fast = self.ema_slow = self.ema_trend = None
        self.htf_bias = self.htf_adx = self.htf_ema = None
        self.fng = None
        self.close = None


def htf_bias(ltf_d, htf_min, fast=50, trend=200, mode="trend", slow=None):
    """Map the last CLOSED higher-timeframe trend to every LTF bar.

    mode="trend": +1 when close > EMA(trend) and EMA(fast) > EMA(trend).
    mode="cross": +1 when EMA(fast) > EMA(slow) and close > EMA(slow).
    mode="slope": +1 when EMA(slow) is rising over the last 3 HTF bars.
    """
    slow = slow or fast * 2
    hd = resample(ltf_d, htf_min)
    hi = E.precompute(hd, fast=fast, slow=slow, trend=trend)
    hms = htf_min * 60_000
    n = len(ltf_d["ts"])
    bias = [0] * n
    adx = [0.0] * n
    ema = [None] * n
    j = -1
    for i, t in enumerate(ltf_d["ts"]):
        while j + 1 < len(hd["ts"]) and hd["ts"][j + 1] + hms <= t:
            j += 1
        if j < 0:
            continue
        c = hd["c"][j]
        ef, es, et = hi.ema_fast[j], hi.ema_slow[j], hi.ema_trend[j]
        if mode == "cross":
            if ef is None or es is None:
                continue
            if ef > es and c > es:
                bias[i] = 1
            elif ef < es and c < es:
                bias[i] = -1
            ema[i] = es
        elif mode == "slope":
            if es is None or j < 3 or hi.ema_slow[j - 3] is None:
                continue
            if es > hi.ema_slow[j - 3] and c > es:
                bias[i] = 1
            elif es < hi.ema_slow[j - 3] and c < es:
                bias[i] = -1
            ema[i] = es
        else:
            if et is None:
                continue
            if c > et and (es is None or es > et):
                bias[i] = 1
            elif c < et and (es is None or es < et):
                bias[i] = -1
            ema[i] = et
        adx[i] = hi.adx[j] or 0.0
    return bias, adx, ema


def add_features(d, htf_min=240, fast=20, slow=50, trend=200,
                 htf_mode="trend", htf_fast=50, htf_slow=100):
    f = Feat()
    ind = E.precompute(d, fast=fast, slow=slow, trend=trend)
    f.ind = ind
    f.atr = ind.atr
    f.rsi = ind.rsi
    f.adx = ind.adx
    f.vol_ma = ind.vol_ma
    f.ema_fast = ind.ema_fast
    f.ema_slow = ind.ema_slow
    f.ema_trend = ind.ema_trend
    f.close = d["c"]
    n = len(d["c"])
    f.rvol = [(d["v"][i] / f.vol_ma[i]) if f.vol_ma[i] else 0.0
               for i in range(n)]
    f.atr_pct = [(f.atr[i] / d["c"][i]) if f.atr[i] else 0.0
                 for i in range(n)]
    f.htf_bias, f.htf_adx, f.htf_ema = htf_bias(
        d, htf_min, fast=htf_fast, trend=200, mode=htf_mode, slow=htf_slow)
    f.fng = fng_aligned(d["ts"])
    return f


# -------------------------------------------------------- S/R + trendline
def sr_trigger(d, f, pivot=3, tol=0.4, max_age=60, reject=False):
    d2 = dict(d)
    d2["_atr"] = f.atr
    d2["_atr2"] = f.atr
    return E.sr_touch_signals(f.ind, d2, pivot=pivot, tol_atr=tol,
                              filter_mode="none", max_age=max_age,
                              require_reject=reject)


def trendline_trigger(d, f, pivot=5, tol=0.25, max_age=60,
                      min_sep=5, max_sep=80, reject=True):
    return E.trendline_signals(f.ind, d, pivot=pivot, tol_atr=tol,
                               filter_mode="none", max_age=max_age,
                               min_sep=min_sep, max_sep=max_sep,
                               require_reject=reject)


# ------------------------------------------------------------ order blocks
def order_block_triggers(d, f, disp=1.0, look=4, max_age=50,
                         max_dist_atr=2.0, reject=True):
    """Supply/demand order blocks.

    A demand block is the last down candle before a bullish displacement close
    (close above the prior high by >= disp*ATR). A supply block is the mirror.
    Entry is a touch of the block body with a rejection close.
    """
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    sig = [None] * n
    demand = []   # [lo, hi, created]
    supply = []
    for i in range(3, n):
        a = f.atr[i]
        if a is None:
            continue
        # 1) touch existing blocks first (created strictly before i)
        for z in demand:
            if z[2] < i and l[i] <= z[1] and h[i] >= z[0]:
                if c[i] > z[0] and (not reject or c[i] > o[i]):
                    sig[i] = 1
                    break
        if sig[i] is None:
            for z in supply:
                if z[2] < i and h[i] >= z[0] and l[i] <= z[1]:
                    if c[i] < z[1] and (not reject or c[i] < o[i]):
                        sig[i] = -1
                        break
        # 2) detect a new displacement block at bar i
        if c[i] > h[i - 1] + disp * a:
            for q in range(i - 1, max(i - look - 1, 1), -1):
                if c[q] < o[q]:
                    demand.append([min(o[q], c[q]), max(o[q], c[q]), i])
                    break
        if c[i] < l[i - 1] - disp * a:
            for q in range(i - 1, max(i - look - 1, 1), -1):
                if c[q] > o[q]:
                    supply.append([min(o[q], c[q]), max(o[q], c[q]), i])
                    break
        # 3) drop broken / stale / far-away blocks
        demand = [z for z in demand
                  if i - z[2] <= max_age and c[i] > z[0]
                  and (c[i] - z[1]) < max_dist_atr * a]
        supply = [z for z in supply
                  if i - z[2] <= max_age and c[i] < z[1]
                  and (z[0] - c[i]) < max_dist_atr * a]
    return sig


def fvg_triggers(d, f, min_gap=0.15, max_age=40, reject=True):
    """Fair-value-gap mitigation entries."""
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    sig = [None] * n
    bull = []   # [lo, hi, created]
    bear = []
    for i in range(3, n):
        a = f.atr[i]
        if a is None:
            continue
        # touch existing gaps
        for z in bull:
            if z[2] < i and l[i] <= z[1] and h[i] >= z[0]:
                if c[i] > z[0] and (not reject or c[i] > o[i]):
                    sig[i] = 1
                    break
        if sig[i] is None:
            for z in bear:
                if z[2] < i and h[i] >= z[0] and l[i] <= z[1]:
                    if c[i] < z[1] and (not reject or c[i] < o[i]):
                        sig[i] = -1
                        break
        # create new 3-bar imbalance at i
        if l[i] > h[i - 2] + min_gap * a:
            bull.append([h[i - 2], l[i], i])
        if h[i] < l[i - 2] - min_gap * a:
            bear.append([h[i], l[i - 2], i])
        bull = [z for z in bull if i - z[2] <= max_age and c[i] > z[0]]
        bear = [z for z in bear if i - z[2] <= max_age and c[i] < z[1]]
    return sig


def sweep_triggers(d, f, look=20, vol_mult=1.3, require_vol=True):
    """Liquidity sweep / stop hunt reversal.

    Short when price pokes above the prior `look`-bar high and closes back
    below it; long on the mirror. High volume strengthens the sweep.
    """
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    sig = [None] * n
    for i in range(look + 1, n):
        rv = f.rvol[i] or 0.0
        if require_vol and rv < vol_mult:
            continue
        hh = max(h[i - look:i])
        ll = min(l[i - look:i])
        if h[i] > hh and c[i] < hh:
            sig[i] = -1
        elif l[i] < ll and c[i] > ll:
            sig[i] = 1
    return sig


def pullback_triggers(d, f, tol=0.25, reject=True, use_slow=False,
                      require_trend=True):
    """Trend pullback: an extended bar, then a dip to the EMA that closes back
    on the trend side (mirror for shorts). Only fires in an LTF trend."""
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    sig = [None] * n
    for i in range(3, n):
        a = f.atr[i]
        ef, es = f.ema_fast[i], f.ema_slow[i]
        if a is None or ef is None or es is None:
            continue
        ref = es if use_slow else ef
        up = (not require_trend) or (ef > es)
        dn = (not require_trend) or (ef < es)
        # previous bar must have been clearly on the trend side of the EMA
        prev_above = l[i - 1] > ref + 0.15 * a
        prev_below = h[i - 1] < ref - 0.15 * a
        if (up and prev_above and l[i] <= ref + tol * a and c[i] > ref
                and (not reject or c[i] > o[i])):
            sig[i] = 1
        elif (dn and prev_below and h[i] >= ref - tol * a and c[i] < ref
              and (not reject or c[i] < o[i])):
            sig[i] = -1
    return sig


def breakout_triggers(d, f, look=20, buf=0.0, close_pos=0.0, body_atr=0.0):
    """Momentum breakout of the prior N-bar range.

    close_pos: require the breakout bar to close in the top/bottom fraction of
    its own range (e.g. 0.7 = strong close). body_atr: require a minimum body
    size in ATR units. Both are optional and causal.
    """
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n = len(c)
    sig = [None] * n
    for i in range(look + 1, n):
        a = f.atr[i]
        if a is None:
            continue
        hh = max(h[i - look:i])
        ll = min(l[i - look:i])
        side = 0
        if c[i] > hh + buf * a:
            side = 1
        elif c[i] < ll - buf * a:
            side = -1
        if not side:
            continue
        rng = h[i] - l[i]
        if close_pos and rng > 0:
            cp = (c[i] - l[i]) / rng
            if side == 1 and cp < close_pos:
                continue
            if side == -1 and cp > 1 - close_pos:
                continue
        if body_atr and abs(c[i] - o[i]) < body_atr * a:
            continue
        sig[i] = side
    return sig


# ------------------------------------------------------------ composition
def merge_first(*lists):
    out = []
    for row in zip(*lists):
        v = None
        for x in row:
            if x:
                v = x
                break
        out.append(v)
    return out


def apply_filters(trig, f, bias="htf", vol_mult=0.0, fng="none",
                  fng_lo=20, fng_hi=80, min_adx=0.0,
                  ema_dist_min=0.0, skip_dow=None, d=None):
    """Apply HTF bias, volume, sentiment, ADX, momentum-extension and
    weekday filters to a trigger list.

    ema_dist_min: require |close - ema_trend| / atr >= this value, i.e. a
    breakout must be meaningfully extended from the trend EMA (skips choppy
    near-EMA breaks). skip_dow: iterable of UTC weekdays (Mon=0) to avoid.
    """
    out = [None] * len(trig)
    for i, s in enumerate(trig):
        if not s:
            continue
        b = f.htf_bias[i]
        et = f.ema_trend[i]
        lb = 0
        if et is not None and f.close[i] is not None:
            lb = 1 if f.close[i] > et else -1
        if bias == "htf" and b != s:
            continue
        if bias == "htf_or_neutral" and b not in (0, s):
            continue
        if bias == "ltf" and lb != s:
            continue
        if bias == "both":
            if b != s or lb != s:
                continue
        if bias == "counter" and b not in (0, -s):
            continue
        if vol_mult and (f.rvol[i] or 0.0) < vol_mult:
            continue
        if min_adx and (f.htf_adx[i] or 0.0) < min_adx:
            continue
        if ema_dist_min:
            ets = f.ema_trend[i]
            atr = f.atr[i]
            if not ets or not atr:
                continue
            if abs(f.close[i] - ets) / atr < ema_dist_min:
                continue
        if skip_dow and d is not None:
            if datetime.fromtimestamp(d["ts"][i] / 1000, timezone.utc).weekday() in skip_dow:
                continue
        v = f.fng[i]
        if fng == "avoid_extremes" and v is not None and (v <= fng_lo or v >= fng_hi):
            continue
        if fng == "fear_only_long" and s == 1 and v is not None and v > 60:
            continue
        if fng == "greed_only_short" and s == -1 and v is not None and v < 40:
            continue
        if fng == "with_sentiment":
            if s == 1 and v is not None and v < 45:
                continue
            if s == -1 and v is not None and v > 55:
                continue
        out[i] = s
    return out


# ------------------------------------------------------------ strategies
def strategy_signals(name, d, f, p):
    """Build a final side list for a named strategy."""
    sr = sr_trigger(d, f, pivot=p.get("sr_pivot", 3), tol=p.get("sr_tol", 0.4),
                    max_age=p.get("sr_max_age", 60), reject=p.get("sr_reject", False))
    tl = trendline_trigger(d, f, pivot=p.get("tl_pivot", 5),
                           tol=p.get("tl_tol", 0.25),
                           max_age=p.get("tl_max_age", 60),
                           reject=p.get("tl_reject", True))
    ob = order_block_triggers(d, f, disp=p.get("ob_disp", 1.0),
                              look=p.get("ob_look", 4),
                              max_age=p.get("ob_max_age", 50),
                              reject=p.get("ob_reject", True))
    fv = fvg_triggers(d, f, min_gap=p.get("fvg_gap", 0.15),
                      max_age=p.get("fvg_max_age", 40),
                      reject=p.get("fvg_reject", True))
    sw = sweep_triggers(d, f, look=p.get("sw_look", 20),
                        vol_mult=p.get("sw_vol", 1.3),
                        require_vol=p.get("sw_require_vol", True))
    pb = pullback_triggers(d, f, tol=p.get("pb_tol", 0.25),
                           reject=p.get("pb_reject", True),
                           use_slow=p.get("pb_use_slow", False))
    bk = breakout_triggers(d, f, look=p.get("bk_look", 20),
                           buf=p.get("bk_buf", 0.0),
                           close_pos=p.get("bk_close", 0.0),
                           body_atr=p.get("bk_body", 0.0))

    if name == "sr":
        trig = sr
    elif name == "trendline":
        trig = tl
    elif name == "ob":
        trig = ob
    elif name == "fvg":
        trig = fv
    elif name == "pullback":
        trig = pb
    elif name == "breakout":
        trig = bk
    elif name == "sweep":
        trig = sw
    elif name == "sr_ob":
        trig = merge_first(sr, ob)
    elif name == "ob_sweep":
        trig = merge_first(ob, sw)
    elif name == "sr_tl":
        trig = merge_first(sr, tl)
    elif name == "all":
        trig = merge_first(sr, tl, ob, fv, sw)
    elif name == "all_no_tl":
        trig = merge_first(sr, ob, fv, sw)
    elif name == "sweep_sr":
        trig = merge_first(sw, sr)
    else:
        raise ValueError(f"unknown strategy {name}")

    return apply_filters(trig, f, bias=p.get("bias", "htf"),
                         vol_mult=p.get("vol_mult", 0.0),
                         fng=p.get("fng", "none"),
                         fng_lo=p.get("fng_lo", 20),
                         fng_hi=p.get("fng_hi", 80),
                         min_adx=p.get("min_adx", 0.0),
                         ema_dist_min=p.get("ema_dist_min", 0.0),
                         skip_dow=p.get("skip_dow"),
                         d=d)
