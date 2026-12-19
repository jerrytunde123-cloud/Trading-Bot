"""Alpha intraday bot: paper / testnet / live trader.

Strategy: 2h N-bar breakout in the direction of a 4h EMA(20/50) cross,
2*ATR stop, distant target, optional partial, optional ATR trailing, and a
time stop. The deployed target profile holds up to 7 days with no trailing.

Safety:
  * paper mode by default, live trading requires trading_enabled + keys
  * per-trade risk %, max concurrent positions, max leverage
  * daily loss pause (auto-clears next UTC day)
  * optional latched max-drawdown pause (`drawdown_pause`, on by default)
  * exchange-side stop-loss / take-profit on every real order
  * one position per symbol; signals only on closed candles

Usage:
  python trader.py --once          # one cycle (cron friendly)
  python trader.py --loop          # run forever (default 60s sleep)
  python trader.py --status
  python trader.py --resume        # clear a drawdown pause and re-baseline peak
"""
import argparse
import csv
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.dirname(HERE)
sys.path.insert(0, HOME)
sys.path.insert(0, HERE)

import exchange as X
import features as F

SETTINGS_FILE = os.path.join(HERE, "settings.json")
STATE_FILE = os.path.join(HERE, "state.json")
LOG_FILE = os.path.join(HERE, "trader.log")
STOP_FILE = os.path.join(HERE, "STOP")
LOCK_FILE = os.path.join(HERE, ".trader.lock")

TF_MIN = 60
BAR_MS = TF_MIN * 60_000
INTERVAL = "60"


# --------------------------------------------------------------- utilities
def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def deep_merge(base, extra):
    out = dict(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


DEFAULT_SETTINGS = {
    "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT",
                "XRPUSDT", "DOGEUSDT", "ADAUSDT", "AVAXUSDT"],
    "timeframe_min": 60,
    "strategy": {
        "family": "ob",
        "bias": "htf",
        "htf": 240,
        "htf_mode": "cross",
        "htf_fast": 20,
        "htf_slow": 50,
        "atr_mult": 2.0,
        "rr": 3.0,
        "partial_at": 0.5,
        "partial_frac": 0.5,
        "timeout_bars": 18,
        "fee": 0.0006,
        "ob_disp": 1.0,
        "ob_look": 4,
        "ob_max_age": 50,
        "ob_reject": True,
        "vol_mult": 0.0,
        "fng": "none",
    },
    "risk_pct": 0.01,
    "max_positions": 3,
    "max_leverage": 3.0,
    "daily_loss_limit_pct": 0.03,
    "max_drawdown_pct": 0.20,
    "drawdown_pause": True,
    "max_data_age_min": 0,
    "min_equity": 100.0,
    "paper_start_equity": 1000.0,
    "paper": True,
    "testnet": True,
    "trading_enabled": False,
    "api_key": "",
    "api_secret": "",
    "telegram_token": "",
    "telegram_chat_id": "",
    "loop_seconds": 60,
}


def configure(settings):
    """Apply timeframe-dependent globals from a settings dict."""
    global TF_MIN, BAR_MS, INTERVAL
    TF_MIN = int(settings.get("timeframe_min", 60))
    BAR_MS = TF_MIN * 60_000
    INTERVAL = {15: "15", 30: "30", 60: "60", 120: "120",
                240: "240"}.get(TF_MIN, str(TF_MIN))


def load_settings(path=None):
    s = load_json(path or SETTINGS_FILE, {})
    s = deep_merge(DEFAULT_SETTINGS, s)
    env_key = os.environ.get("BYBIT_API_KEY")
    env_secret = os.environ.get("BYBIT_API_SECRET")
    if env_key and env_secret:
        s["api_key"], s["api_secret"] = env_key, env_secret
    configure(s)
    return s


def profile_paths(settings_path):
    stem = os.path.splitext(os.path.basename(settings_path))[0]
    if stem == "settings":
        return os.path.join(HERE, "state.json"), os.path.join(HERE, "trader.log")
    tag = stem[len("settings_"):] if stem.startswith("settings_") else stem
    return (os.path.join(HERE, f"state_{tag}.json"),
            os.path.join(HERE, f"trader_{tag}.log"))


def send_telegram(settings, text):
    token = settings.get("telegram_token")
    chat = settings.get("telegram_chat_id")
    if not token or not chat:
        return
    try:
        import requests
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text,
                            "disable_web_page_preview": True},
                      timeout=10)
    except Exception as e:
        log(f"telegram error: {str(e)[:80]}")


# ----------------------------------------------------------------- state
def fresh_state(settings):
    eq = float(settings.get("paper_start_equity", 1000.0))
    return {
        "paper_equity": eq,
        "peak_equity": eq,
        "day": "",
        "day_start_equity": eq,
        "paused": False,
        "pause_reason": "",
        "positions": {},
        "last_signal_ts": {},
        "stats": {"trades": 0, "wins": 0, "losses": 0, "be": 0,
                  "total_r": 0.0, "realized_usd": 0.0, "partials": 0},
    }


def load_state(settings):
    st = load_json(STATE_FILE, None)
    if not st or "stats" not in st:
        st = fresh_state(settings)
        save_json(STATE_FILE, st)
    return st


# ------------------------------------------------------------ market data
_BAR_CACHE = {}
_LAST_FETCH = {}
_LAST_SOURCE = {}
_BREAKER_UNTIL = 0.0
_BIN_BREAKER_UNTIL = 0.0


def _binance_history(symbol, want=3200):
    """Page Binance public klines backwards (fallback when Bybit is down)."""
    out = []
    end = None
    while len(out) < want:
        batch = X.binance_klines(symbol, INTERVAL, limit=1000, end_time=end)
        if not batch:
            break
        out = batch + out
        end = batch[0]["ts"] - 1
        if len(batch) < 1000:
            break
    seen = {}
    for b in out:
        seen[b["ts"]] = b
    return [seen[t] for t in sorted(seen)]


def _bybit_klines(symbol, limit=1000, end=None):
    params = {"category": "linear", "symbol": symbol,
              "interval": INTERVAL, "limit": min(limit, 1000)}
    if end:
        params["end"] = int(end)
    last = None
    for host in (X.MAIN, X.TEST):
        try:
            r = X.requests.get(host + "/v5/market/kline", params=params,
                               timeout=(5, 12))
            j = r.json()
            if j.get("retCode") == 0:
                rows = j["result"]["list"][::-1]
                return [{"ts": int(k[0]), "o": float(k[1]), "h": float(k[2]),
                         "l": float(k[3]), "c": float(k[4]),
                         "v": float(k[5])} for k in rows]
            last = f"{j.get('retCode')} {j.get('retMsg')}"
        except Exception as e:
            last = str(e)
    raise RuntimeError(f"bybit klines: {last}")


def _bybit_history(symbol, want=3200):
    """Page backwards so EMA200 on the 4h series is fully warmed up."""
    out = []
    end = None
    while len(out) < want:
        batch = _bybit_klines(symbol, 1000, end=end)
        if not batch:
            break
        out = batch + out
        end = batch[0]["ts"] - 1
        if len(batch) < 1000:
            break
    # de-duplicate and sort
    seen = {}
    for b in out:
        seen[b["ts"]] = b
    return [seen[t] for t in sorted(seen)]


def _local_bars(symbol):
    path = os.path.join(HOME, "bot_work", "data", f"{symbol}_15m.csv")
    if not os.path.exists(path):
        return None
    rows = []
    try:
        with open(path) as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                rows.append({"ts": int(row[0]), "o": float(row[1]),
                             "h": float(row[2]), "l": float(row[3]),
                             "c": float(row[4]), "v": float(row[5])})
    except (OSError, ValueError, IndexError):
        return None
    rows.sort(key=lambda b: b["ts"])
    # aggregate 15m -> 1h
    out, cur = [], None
    for b in rows:
        bucket = b["ts"] - b["ts"] % BAR_MS
        if cur is None or bucket != cur["ts"]:
            if cur:
                out.append(cur)
            cur = {"ts": bucket, "o": b["o"], "h": b["h"],
                   "l": b["l"], "c": b["c"], "v": b["v"]}
        else:
            cur["h"] = max(cur["h"], b["h"])
            cur["l"] = min(cur["l"], b["l"])
            cur["c"] = b["c"]
            cur["v"] += b["v"]
    if cur:
        out.append(cur)
    return out[-4000:]


def fetch_bars(symbol, limit=None):
    """Fetch closed candles: Bybit -> Binance public -> local cache."""
    global _BREAKER_UNTIL, _BIN_BREAKER_UNTIL
    if limit is None:
        limit = {60: 3200, 120: 1800, 240: 1200}.get(TF_MIN, 3200)
    now = time.time()
    if symbol in _BAR_CACHE and now - _LAST_FETCH.get(symbol, 0) < 40:
        return _BAR_CACHE[symbol]
    if now >= _BREAKER_UNTIL:
        try:
            bars = _bybit_history(symbol, limit)
            bars = [b for b in bars if b["ts"] + BAR_MS <= int(now * 1000)]
            if len(bars) >= 1000:
                _BAR_CACHE[symbol] = bars
                _LAST_FETCH[symbol] = now
                _LAST_SOURCE[symbol] = "bybit"
                return bars
        except Exception as e:
            log(f"{symbol} bybit data: {str(e)[:90]}")
            _BREAKER_UNTIL = now + 300
    if now >= _BIN_BREAKER_UNTIL:
        try:
            bars = _binance_history(symbol, limit)
            bars = [b for b in bars if b["ts"] + BAR_MS <= int(now * 1000)]
            if len(bars) >= 1000:
                log(f"{symbol} data via Binance fallback ({len(bars)} bars)")
                _BAR_CACHE[symbol] = bars
                _LAST_FETCH[symbol] = now
                _LAST_SOURCE[symbol] = "binance"
                return bars
        except Exception as e:
            log(f"{symbol} binance data: {str(e)[:90]}")
            _BIN_BREAKER_UNTIL = now + 300
    local = _local_bars(symbol)
    if local:
        local = [b for b in local if b["ts"] + BAR_MS <= int(now * 1000)]
        if len(local) >= 500:
            _LAST_SOURCE[symbol] = "local"
            return local
    if symbol in _BAR_CACHE:
        return _BAR_CACHE[symbol]
    return None


def data_is_fresh(bars, max_age_min):
    """True if the newest bar is recent enough to trade. 0 disables the check."""
    if not max_age_min:
        return True
    if not bars:
        return False
    closed_at = bars[-1]["ts"] + BAR_MS
    age_min = (time.time() * 1000 - closed_at) / 60_000
    return age_min <= max_age_min


# --------------------------------------------------------------- signals
def compute_features(settings, bars):
    p = settings["strategy"]
    d = {k: [b[k] for b in bars] for k in ("ts", "o", "h", "l", "c", "v")}
    f = F.add_features(d, htf_min=int(p.get("htf", 240)),
                       htf_mode=p.get("htf_mode", "cross"),
                       htf_fast=p.get("htf_fast", 20),
                       htf_slow=p.get("htf_slow", 50),
                       trend=p.get("trend", 200))
    return d, f


def latest_signal(settings, symbol, mode="paper"):
    """Return the newest closed-bar signal dict, or None."""
    p = settings["strategy"]
    bars = fetch_bars(symbol)
    if not bars or len(bars) < 300:
        return None
    if mode != "paper" and not data_is_fresh(
            bars, settings.get("max_data_age_min", 0)):
        log(f"{symbol}: stale market data — entry skipped")
        return None
    d, f = compute_features(settings, bars)
    sigs = F.strategy_signals(p.get("family", "ob"), d, f, p)
    i = len(bars) - 1
    side = sigs[i]
    if not side:
        return None
    atr = f.atr[i]
    if not atr:
        return None
    return {"ts": d["ts"][i], "side": side, "atr": atr,
            "close": d["c"][i], "i": i,
            "bias": f.htf_bias[i], "rvol": f.rvol[i] or 0.0}


def notify_signal(settings, symbol, sig, mode, skipped=None):
    """Telegram alert the moment a fresh entry signal is detected.

    Sent even when the trade is not taken (e.g. max positions open) so the
    user can see every signal. Deduped by the caller via last_signal_ts.
    """
    if not settings.get("telegram_token") or not settings.get("telegram_chat_id"):
        return
    if settings.get("signal_alerts", True) is False:
        return
    p = settings["strategy"]
    side = sig["side"]
    side_name = "LONG" if side == 1 else "SHORT"
    entry = sig["close"]
    sl, tp, risk = make_levels(entry, side, sig["atr"], p)
    rr = abs(tp - entry) / max(abs(sl - entry), 1e-9)
    b = sig.get("bias")
    bias_txt = "up" if b and b > 0 else ("down" if b and b < 0 else "flat")
    lines = [
        f"📡 SIGNAL {symbol} {side_name}",
        f"Entry: {entry:.6g}",
        f"SL: {sl:.6g}",
        f"TP: {tp:.6g} ({rr:.1f}R)",
        f"Risk: {settings['risk_pct']*100:.1f}%",
        f"ATR: {sig['atr']:.6g}  Bias: {bias_txt}",
        f"Mode: {mode}",
    ]
    if skipped:
        lines.append(f"⚠️ Not taken: {skipped}")
    send_telegram(settings, "\n".join(lines))


# --------------------------------------------------------------- sizing
_INSTRUMENTS = {}


def get_instrument(bybit, symbol):
    if symbol not in _INSTRUMENTS:
        _INSTRUMENTS[symbol] = bybit.instrument(symbol)
    return _INSTRUMENTS[symbol]


def calc_size(settings, symbol, entry, sl, equity, live, bybit):
    risk_usd = equity * settings["risk_pct"]
    dist = abs(entry - sl)
    if dist <= 0 or risk_usd <= 0:
        return None
    qty = risk_usd / dist
    if qty * entry > equity * settings["max_leverage"]:
        qty = equity * settings["max_leverage"] / entry
    if live:
        inst = get_instrument(bybit, symbol)
        qty = X.round_step(qty, inst["qty_step"])
        if qty < inst["min_qty"] or qty * entry < inst["min_notional"]:
            return None
    else:
        qty = round(qty, 6)
    if qty <= 0:
        return None
    return {"qty": qty, "risk_usd": risk_usd, "notional": qty * entry}


def make_levels(entry, side, atr, p):
    risk = p["atr_mult"] * atr
    sl = entry - side * risk
    tp = entry + side * p["rr"] * risk
    return sl, tp, risk


# --------------------------------------------------------------- risk gate
def equity_now(mode, state, bybit):
    if mode == "paper":
        return float(state.get("paper_equity", 1000.0))
    try:
        return bybit.wallet_equity()
    except Exception as e:
        log(f"equity fetch failed: {e}")
        return float(state.get("last_equity", 0) or 0)


def risk_gate(settings, state, equity, mode):
    if os.path.exists(STOP_FILE):
        return False, "STOP file present"
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if state.get("day") != day:
        state["day"] = day
        state["day_start_equity"] = equity
        if state.get("pause_reason") == "daily loss limit":
            state["paused"] = False
            state["pause_reason"] = ""
    if state.get("paused"):
        return False, state.get("pause_reason", "paused")
    if len(state.get("positions", {})) >= settings["max_positions"]:
        return False, "max positions"
    if equity < settings.get("min_equity", 100):
        return False, "equity below minimum"
    dstart = state.get("day_start_equity") or equity
    if dstart > 0 and (equity - dstart) / dstart <= -settings["daily_loss_limit_pct"]:
        state["paused"] = True
        state["pause_reason"] = "daily loss limit"
        return False, "daily loss limit"
    peak = state.get("peak_equity") or equity
    if equity > peak:
        state["peak_equity"] = equity
        peak = equity
    if (settings.get("drawdown_pause", True) and peak > 0
            and (peak - equity) / peak >= settings["max_drawdown_pct"]):
        state["paused"] = True
        state["pause_reason"] = "max drawdown"
        send_telegram(settings, "🛑 Max drawdown reached — trading paused.")
        return False, "max drawdown"
    return True, ""


# --------------------------------------------------------------- entries
def open_trade(settings, state, mode, bybit, symbol, sig, equity):
    p = settings["strategy"]
    side = sig["side"]
    side_name = "LONG" if side == 1 else "SHORT"
    entry = sig["close"]
    sl, tp, risk = make_levels(entry, side, sig["atr"], p)
    # a 50R target can be negative for shorts; the exchange would reject it.
    order_tp = tp if tp and tp > 0 else None
    size = calc_size(settings, symbol, entry, sl, equity,
                     live=(mode != "paper"), bybit=bybit)
    if not size:
        log(f"{symbol}: size too small, skipped")
        return False
    qty = size["qty"]
    order_id = None

    if mode != "paper":
        try:
            bybit.set_leverage(symbol, settings["max_leverage"])
            side_str = "Buy" if side == 1 else "Sell"
            res = bybit.market_order(symbol, side_str, qty, sl=sl, tp=order_tp)
            order_id = res.get("orderId")
            time.sleep(0.8)
            ps = [x for x in bybit.positions(symbol)
                  if float(x.get("size", 0)) > 0]
            if ps:
                x = ps[0]
                entry = float(x.get("avgPrice") or entry)
                qty = float(x.get("size") or qty)
                sl, tp, risk = make_levels(entry, side, sig["atr"], p)
                order_tp = tp if tp and tp > 0 else None
                try:
                    bybit.set_trading_stop(symbol, sl=sl, tp=order_tp)
                except Exception as e:
                    log(f"{symbol}: stop update failed {e}")
        except Exception as e:
            log(f"{symbol}: ORDER FAILED {e}")
            send_telegram(settings, f"⚠️ Order failed {symbol}: {e}")
            return False

    pos = {
        "symbol": symbol, "side": side, "side_name": side_name,
        "entry": entry, "qty": qty, "initial_qty": qty,
        "sl": sl, "tp": tp, "risk_usd": abs(entry - sl) * qty,
        "atr": sig["atr"], "partial_done": False, "realized": 0.0,
        "risk_dist": abs(entry - sl), "mfe_r": 0.0,
        "entry_fee": entry * qty * p["fee"], "fee": p["fee"],
        "trail_atr": p.get("trail_atr", 0.0),
        "be_buffer": p.get("be_buffer", 0.0012),
        "entry_bar_ts": sig["ts"], "opened_at": int(time.time()),
        "last_checked_ts": sig["ts"], "mode": mode, "order_id": order_id,
    }
    state["positions"][symbol] = pos
    state["last_signal_ts"][symbol] = sig["ts"]
    save_json(STATE_FILE, state)

    rr = abs(tp - entry) / max(abs(sl - entry), 1e-9)
    log(f"OPEN {mode} {symbol} {side_name} @ {entry:.6g} qty={qty} "
        f"sl={sl:.6g} tp={tp:.6g}")
    send_telegram(settings, (
        f"✅ FILLED {side_name} {symbol} ({mode})\n"
        f"Qty: {qty}\n"
        f"Entry: {entry:.6g}\n"
        f"Risk: ${size['risk_usd']:.2f} "
        f"({settings['risk_pct']*100:.1f}%)\n"
        f"Notional: ${size['notional']:.2f}"))
    return True


# ------------------------------------------------------------- management
def be_level(pos):
    return pos["entry"] * (1 + pos["side"] * pos.get("be_buffer", 0.0012))


def partial_price(pos, p):
    return pos["entry"] + pos["side"] * p.get("partial_at", 0.5) * abs(
        pos["tp"] - pos["entry"])


def close_record(settings, state, mode, pos, exit_price, reason, net_usd=None):
    if net_usd is None:
        gross = pos["realized"] + (exit_price - pos["entry"]) * pos["side"] * pos["qty"]
        fee = exit_price * pos["qty"] * pos["fee"] + pos["entry_fee"]
        net_usd = gross - fee
    risk = pos.get("risk_usd") or 0
    r = net_usd / risk if risk > 0 else 0.0
    st = state["stats"]
    st["trades"] += 1
    if net_usd > 0:
        st["wins"] += 1
    elif abs(net_usd) < 0.05 * risk:
        st["be"] += 1
    else:
        st["losses"] += 1
    st["total_r"] += r
    st["realized_usd"] += net_usd
    if mode == "paper":
        state["paper_equity"] = float(state.get("paper_equity", 1000)) + net_usd
    state["positions"].pop(pos["symbol"], None)
    save_json(STATE_FILE, state)
    tag = "✅ WIN" if net_usd > 0 else ("➖ BE" if abs(net_usd) < 0.05 * risk else "❌ LOSS")
    log(f"CLOSE {pos['symbol']} {reason} {r:+.2f}R ${net_usd:+.2f}")
    send_telegram(settings, (
        f"{tag} {pos['symbol']} {pos['side_name']} ({reason})\n"
        f"Entry {pos['entry']:.6g} → {exit_price:.6g}\n"
        f"Result: {r:+.2f}R (${net_usd:+.2f})\n"
        f"Stats: {st['wins']}W/{st['losses']}L/{st['be']}BE "
        f"{st['total_r']:+.1f}R"))


def do_partial(settings, state, mode, bybit, pos, price):
    p = settings["strategy"]
    frac = p.get("partial_frac", 0.5)
    pqty = pos["qty"] * frac
    if mode == "paper":
        pqty = round(pqty, 8)
        gross = (price - pos["entry"]) * pos["side"] * pqty
        pos["realized"] += gross - price * pqty * p["fee"]
    else:
        inst = get_instrument(bybit, pos["symbol"])
        pqty = X.round_step(pqty, inst["qty_step"])
        if pqty < inst["min_qty"]:
            log(f"{pos['symbol']}: partial below min, skipping")
            return
        try:
            side_str = "Buy" if pos["side"] == 1 else "Sell"
            bybit.close_position(pos["symbol"], side_str, pqty)
        except Exception as e:
            log(f"{pos['symbol']}: partial failed {e}")
            return
    pos["qty"] -= pqty
    pos["partial_done"] = True
    pos["sl"] = be_level(pos)
    if mode != "paper":
        try:
            bybit.set_trading_stop(
                pos["symbol"], sl=pos["sl"],
                tp=pos["tp"] if pos["tp"] and pos["tp"] > 0 else None)
        except Exception as e:
            log(f"{pos['symbol']}: BE stop failed {e}")
    state["stats"]["partials"] += 1
    save_json(STATE_FILE, state)
    log(f"PARTIAL {pos['symbol']} {pqty} @ {price:.6g}, SL→BE")
    send_telegram(settings, (
        f"💰 TP1 {pos['symbol']} {pos['side_name']}\n"
        f"Closed {pqty} at {price:.6g}\nSL → break-even."))


def _init_mfe(pos, bars):
    """Rebuild MFE (R) for a position saved before early-exit tracking."""
    risk = pos.get("risk_dist") or abs(pos["entry"] - pos["sl"])
    if not risk:
        return 0.0
    m = pos.get("mfe_r") or 0.0
    start = pos.get("entry_bar_ts", 0)
    last = pos.get("last_checked_ts", 0)
    for b in bars:
        if b["ts"] <= start or (last and b["ts"] > last):
            continue
        if pos["side"] == 1:
            m = max(m, (b["h"] - pos["entry"]) / risk)
        else:
            m = max(m, (pos["entry"] - b["l"]) / risk)
    return m


def manage_paper(settings, state, pos, bars, atr_by_ts=None):
    p = settings["strategy"]
    side = pos["side"]
    last = pos.get("last_checked_ts", 0)
    trail = pos.get("trail_atr", 0.0) or p.get("trail_atr", 0.0) or 0.0
    risk_dist = pos.get("risk_dist") or abs(pos["entry"] - pos["sl"])
    if pos.get("mfe_r") is None:
        pos["mfe_r"] = _init_mfe(pos, bars)
    early_bars = int(p.get("early_exit_bars", 0) or 0)
    early_mfe = p.get("early_exit_if_mfe_below")
    for b in bars:
        if b["ts"] <= last:
            continue
        # 1) stop first (worst case)
        if (side == 1 and b["l"] <= pos["sl"]) or (side == -1 and b["h"] >= pos["sl"]):
            close_record(settings, state, "paper", pos, pos["sl"],
                         "BE" if pos["partial_done"] else "SL")
            return
        # 2) half-way partial then break-even
        if not pos["partial_done"] and p.get("partial_at"):
            trg = partial_price(pos, p)
            if (side == 1 and b["h"] >= trg) or (side == -1 and b["l"] <= trg):
                do_partial(settings, state, "paper", None, pos, trg)
        # 3) full target
        if (side == 1 and b["h"] >= pos["tp"]) or (side == -1 and b["l"] <= pos["tp"]):
            close_record(settings, state, "paper", pos, pos["tp"], "TP")
            return
        # 4) ATR trailing stop (applies from the next bar, like the engine)
        if trail and atr_by_ts:
            a = atr_by_ts.get(b["ts"])
            if a:
                if side == 1:
                    pos["sl"] = max(pos["sl"], b["h"] - trail * a)
                else:
                    pos["sl"] = min(pos["sl"], b["l"] + trail * a)
        # 5) track MFE and cut slow trades early
        if risk_dist:
            if side == 1:
                pos["mfe_r"] = max(pos.get("mfe_r") or 0.0,
                                   (b["h"] - pos["entry"]) / risk_dist)
            else:
                pos["mfe_r"] = max(pos.get("mfe_r") or 0.0,
                                   (pos["entry"] - b["l"]) / risk_dist)
        pos["last_checked_ts"] = b["ts"]
        held = (b["ts"] - pos["entry_bar_ts"]) // BAR_MS
        if (early_bars and early_mfe is not None and held >= early_bars
                and (pos.get("mfe_r") or 0.0) < early_mfe):
            close_record(settings, state, "paper", pos, b["c"], "EARLY")
            return
        # 6) time stop
        if p.get("timeout_bars") and held >= p["timeout_bars"]:
            close_record(settings, state, "paper", pos, b["c"], "TIME")
            return
    save_json(STATE_FILE, state)


def manage_live(settings, state, mode, bybit, pos, bars, atr_by_ts=None):
    """Exchange owns SL/TP. We handle partial, trailing and the time stop."""
    p = settings["strategy"]
    sym = pos["symbol"]
    size_now = 0.0
    avg = pos["entry"]
    try:
        ps = [x for x in bybit.positions(sym) if float(x.get("size", 0)) > 0]
        if ps:
            size_now = float(ps[0].get("size", 0))
            avg = float(ps[0].get("avgPrice") or pos["entry"])
    except Exception as e:
        log(f"{sym}: position check failed {e}")
        return
    if size_now == 0:
        # closed by the exchange (SL/TP) — approximate record from last price
        try:
            price = bybit.ticker(sym)
            rows = bybit.closed_pnl(sym, limit=5)
            pnl = None
            for row in rows:
                if abs(float(row.get("avgEntryPrice", 0)) - pos["entry"]) < 1e-6:
                    pnl = float(row.get("closedPnl", 0))
                    price = float(row.get("avgExitPrice", price))
                    break
            close_record(settings, state, mode, pos, price, "EXCHANGE", net_usd=pnl)
        except Exception as e:
            log(f"{sym}: reconcile failed {e}")
        return
    side = pos["side"]
    trail = pos.get("trail_atr", 0.0) or p.get("trail_atr", 0.0) or 0.0
    last = pos.get("last_checked_ts", 0)
    risk_dist = pos.get("risk_dist") or abs(pos["entry"] - pos["sl"])
    if pos.get("mfe_r") is None:
        pos["mfe_r"] = _init_mfe(pos, bars)
    early_bars = int(p.get("early_exit_bars", 0) or 0)
    early_mfe = p.get("early_exit_if_mfe_below")
    for b in bars:
        if b["ts"] <= last:
            continue
        if not pos["partial_done"] and p.get("partial_at"):
            trg = partial_price(pos, p)
            if (side == 1 and b["h"] >= trg) or (side == -1 and b["l"] <= trg):
                do_partial(settings, state, mode, bybit, pos, trg)
        if trail and atr_by_ts:
            a = atr_by_ts.get(b["ts"])
            if a:
                old = pos["sl"]
                if side == 1:
                    cand = min(b["h"] - trail * a, b["c"] * 0.999)
                    pos["sl"] = max(pos["sl"], cand)
                else:
                    cand = max(b["l"] + trail * a, b["c"] * 1.001)
                    pos["sl"] = min(pos["sl"], cand)
                if pos["sl"] != old:
                    try:
                        bybit.set_trading_stop(
                            sym, sl=pos["sl"],
                            tp=pos["tp"] if pos["tp"] and pos["tp"] > 0 else None)
                    except Exception as e:
                        log(f"{sym}: trail stop update failed {e}")
        pos["last_checked_ts"] = b["ts"]
        held = (b["ts"] - pos["entry_bar_ts"]) // BAR_MS
        if risk_dist:
            if side == 1:
                pos["mfe_r"] = max(pos.get("mfe_r") or 0.0,
                                   (b["h"] - pos["entry"]) / risk_dist)
            else:
                pos["mfe_r"] = max(pos.get("mfe_r") or 0.0,
                                   (pos["entry"] - b["l"]) / risk_dist)
        if (early_bars and early_mfe is not None and held >= early_bars
                and (pos.get("mfe_r") or 0.0) < early_mfe):
            try:
                bybit.close_position(sym, "Buy" if side == 1 else "Sell",
                                     pos["qty"])
                close_record(settings, state, mode, pos,
                             bybit.ticker(sym), "EARLY")
            except Exception as e:
                log(f"{sym}: early close failed {e}")
            return
        if p.get("timeout_bars") and held >= p["timeout_bars"]:
            try:
                bybit.close_position(sym, "Buy" if side == 1 else "Sell",
                                     pos["qty"])
                close_record(settings, state, mode, pos,
                             bybit.ticker(sym), "TIME")
            except Exception as e:
                log(f"{sym}: time close failed {e}")
            return
    save_json(STATE_FILE, state)


# ----------------------------------------------------------------- cycle
def run_cycle(settings, state, mode, bybit):
    equity = equity_now(mode, state, bybit)
    state["last_equity"] = equity

    # manage existing positions first
    for sym in list(state["positions"].keys()):
        pos = state["positions"].get(sym)
        if not pos:
            continue
        bars = fetch_bars(sym)
        if not bars:
            log(f"{sym}: no bars to manage position")
            continue
        if mode != "paper" and not data_is_fresh(
                bars, settings.get("max_data_age_min", 0)):
            log(f"{sym}: stale market data — management skipped")
            continue
        d, f = compute_features(settings, bars)
        atr_by_ts = {b["ts"]: f.atr[k] for k, b in enumerate(bars)}
        if mode == "paper":
            manage_paper(settings, state, pos, bars, atr_by_ts)
        else:
            manage_live(settings, state, mode, bybit, pos, bars, atr_by_ts)

    equity = equity_now(mode, state, bybit)
    ok, why = risk_gate(settings, state, equity, mode)
    if not ok:
        log(f"risk gate: {why} (equity {equity:.2f})")
        save_json(STATE_FILE, state)
        return

    # look for new entries on the latest closed bar
    for sym in settings["symbols"]:
        if sym in state["positions"]:
            continue
        sig = latest_signal(settings, sym, mode)
        if not sig:
            continue
        if state.get("last_signal_ts", {}).get(sym) == sig["ts"]:
            continue          # already signalled / acted on this bar
        state["last_signal_ts"][sym] = sig["ts"]
        at_cap = len(state["positions"]) >= settings["max_positions"]
        notify_signal(settings, sym, sig, mode,
                      skipped="max positions open" if at_cap else None)
        if at_cap:
            continue
        if not open_trade(settings, state, mode, bybit, sym, sig, equity):
            continue
        equity = equity_now(mode, state, bybit)

    save_json(STATE_FILE, state)


def status(settings, state):
    st = state.get("stats", {})
    n = st.get("trades", 0)
    wr = 100 * st.get("wins", 0) / n if n else 0.0
    print(f"mode={'paper' if settings['paper'] else ('testnet' if settings['testnet'] else 'LIVE')}")
    print(f"trading_enabled={settings['trading_enabled']} "
          f"risk={settings['risk_pct']*100:.2f}% "
          f"dd_latch={settings.get('drawdown_pause', True)} "
          f"paused={state.get('paused')} reason={state.get('pause_reason')!r}")
    print(f"equity={state.get('paper_equity'):.2f} peak={state.get('peak_equity'):.2f}")
    print(f"trades={n} WR={wr:.1f}% totalR={st.get('total_r', 0):+.2f} "
          f"realized=${st.get('realized_usd', 0):+.2f}")
    print(f"open positions={len(state.get('positions', {}))}")
    for sym, pos in state.get("positions", {}).items():
        print(f"  {sym} {pos['side_name']} entry={pos['entry']:.6g} "
              f"qty={pos['qty']} sl={pos['sl']:.6g} tp={pos['tp']:.6g}")


def run_mode(settings):
    live = not settings["paper"]
    if live and settings["trading_enabled"] is not True:
        log("live mode requested but trading_enabled is false — refusing")
        return None
    if live and (not settings["api_key"] or not settings["api_secret"]):
        log("live mode requires api_key/api_secret (or BYBIT_API_KEY/SECRET)")
        return None
    bybit = X.Bybit(settings["api_key"], settings["api_secret"],
                    testnet=bool(settings["testnet"]))
    return "paper" if settings["paper"] else ("testnet" if settings["testnet"] else "live"), bybit


def main():
    global SETTINGS_FILE, STATE_FILE, LOG_FILE
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--settings", default=os.environ.get("ALPHA_SETTINGS",
                                                         SETTINGS_FILE))
    args = ap.parse_args()

    SETTINGS_FILE = os.path.abspath(args.settings)
    STATE_FILE, LOG_FILE = profile_paths(SETTINGS_FILE)
    settings = load_settings(SETTINGS_FILE)
    if settings.get("state_file"):
        STATE_FILE = os.path.join(HERE, settings["state_file"])
    if settings.get("log_file"):
        LOG_FILE = os.path.join(HERE, settings["log_file"])
    state = load_state(settings)

    if args.resume:
        state["paused"] = False
        state["pause_reason"] = ""
        state["peak_equity"] = max(float(state.get("paper_equity", 1000)),
                                   float(state.get("last_equity", 0) or 0))
        save_json(STATE_FILE, state)
        log("resumed and re-baselined peak equity")
        return

    if args.status:
        status(settings, state)
        return

    if args.selftest:
        sig = latest_signal(settings, settings["symbols"][0])
        print("settings:", json.dumps(settings["strategy"], indent=2))
        print("latest signal:", sig)
        print("paper equity:", state.get("paper_equity"))
        return

    resolved = run_mode(settings)
    if not resolved:
        return
    mode, bybit = resolved
    log(f"start mode={mode} tf={TF_MIN}m symbols={len(settings['symbols'])} "
        f"max_pos={settings['max_positions']} risk={settings['risk_pct']*100:.1f}%")

    running = True

    def stop(_sig, _frm):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    if args.once:
        run_cycle(settings, state, mode, bybit)
        return

    while running:
        try:
            run_cycle(settings, state, mode, bybit)
        except Exception as e:
            log(f"cycle error: {type(e).__name__}: {str(e)[:140]}")
        # sleep until slightly after the next candle close
        if args.loop:
            now = time.time()
            step = TF_MIN * 60
            nxt = (int(now) // step + 1) * step + 5
            while running and time.time() < nxt:
                time.sleep(3)
        else:
            break


if __name__ == "__main__":
    main()
