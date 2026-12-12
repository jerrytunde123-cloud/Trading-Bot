"""End-to-end tests for the alpha paper trader and risk gate."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import features as F
import trader as T

T.STATE_FILE = os.path.join(T.HERE, "test_state.json")

settings = T.load_settings()
p = settings["strategy"]


def local_series(sym="BTCUSDT"):
    bars = T._local_bars(sym)
    d = {k: [b[k] for b in bars] for k in ("ts", "o", "h", "l", "c", "v")}
    f = F.add_features(d, htf_min=p["htf"], htf_mode=p["htf_mode"],
                       htf_fast=p["htf_fast"], htf_slow=p["htf_slow"])
    sig = F.strategy_signals(p["family"], d, f, p)
    atr_by_ts = {bars[k]["ts"]: f.atr[k] for k in range(len(bars))}
    return bars, d, f, sig, atr_by_ts


bars, d, f, sig, atr_by_ts = local_series()
idx = [i for i in range(len(bars) - 1200, len(bars) - 120) if sig[i]]
assert idx, "no historical signal to test"
i = idx[-1]
s = {"ts": d["ts"][i], "side": sig[i], "atr": f.atr[i],
     "close": d["c"][i], "i": i}

state = T.fresh_state(settings)
T.save_json(T.STATE_FILE, state)
ok = T.open_trade(settings, state, "paper", None, "BTCUSDT", s, 1000.0)
assert ok, "open_trade failed"
pos = state["positions"]["BTCUSDT"]
assert pos["side"] == sig[i]
assert abs(pos["risk_usd"] - 1000.0 * settings["risk_pct"]) < 0.01

# feed the following bars; the trade must close within the max hold or on exit
future = bars[i + 1:]
n0 = state["stats"]["trades"]
for b in future:
    if "BTCUSDT" not in state["positions"]:
        break
    T.manage_paper(settings, state, state["positions"]["BTCUSDT"], [b],
                   atr_by_ts)
assert "BTCUSDT" not in state["positions"], "trade never closed"
st = state["stats"]
assert st["trades"] == n0 + 1
print(f"paper lifecycle ok: side={pos['side_name']} "
      f"entry={pos['entry']:.2f} exit_reason-> closed, "
      f"R={st['total_r']:+.2f} equity={state['paper_equity']:.2f}")

# timeout path: force a position that neither hits SL nor TP
state2 = T.fresh_state(settings)
bar = {"ts": 1_700_000_000_000, "o": 100.0, "h": 100.1, "l": 99.9,
       "c": 100.0, "v": 1.0}
pos2 = {"symbol": "TESTUSDT", "side": 1, "side_name": "LONG", "entry": 100.0,
        "qty": 1.0, "sl": 90.0, "tp": 130.0, "risk_usd": 10.0, "atr": 5.0,
        "partial_done": False, "realized": 0.0, "entry_fee": 0.06,
        "entry_bar_ts": bar["ts"], "last_checked_ts": bar["ts"], "fee": 0.0006}
state2["positions"]["TESTUSDT"] = pos2
for k in range(1, 91):
    b = dict(bar)
    b["ts"] = bar["ts"] + k * T.BAR_MS
    T.manage_paper(settings, state2, state2["positions"]["TESTUSDT"], [b])
    if "TESTUSDT" not in state2["positions"]:
        break
assert "TESTUSDT" not in state2["positions"], "timeout did not close"
print(f"timeout ok: R={state2['stats']['total_r']:+.2f}")

# trailing: a long's stop must ratchet up as price rises
state5 = T.fresh_state(settings)
pos5 = {"symbol": "TRAILUSDT", "side": 1, "side_name": "LONG", "entry": 100.0,
        "qty": 1.0, "sl": 95.0, "tp": 400.0, "risk_usd": 5.0, "atr": 1.0,
        "partial_done": True, "realized": 0.0, "entry_fee": 0.0, "fee": 0.0,
        "trail_atr": 2.0, "entry_bar_ts": 1_700_000_000_000,
        "last_checked_ts": 1_700_000_000_000}
state5["positions"]["TRAILUSDT"] = pos5
last_sl = pos5["sl"]
for k in range(1, 5):
    b = {"ts": 1_700_000_000_000 + k * T.BAR_MS,
         "o": 101 + k, "h": 102 + k, "l": 100.5 + k, "c": 101.5 + k, "v": 1.0}
    T.manage_paper(settings, state5, pos5, [b], {b["ts"]: 1.0})
    assert pos5["sl"] >= last_sl, "trailing stop moved backwards"
    assert abs(pos5["sl"] - (b["h"] - 2.0)) < 1e-9, (pos5["sl"], b["h"])
    last_sl = pos5["sl"]
print(f"trailing ok: stop ratcheted to {pos5['sl']:.2f}")

# risk gate: daily pause auto-clears on a new day, drawdown pause latches
state3 = T.fresh_state(settings)
state3["paper_equity"] = 1000.0
state3["peak_equity"] = 1000.0
state3["day"] = "2000-01-01"
state3["day_start_equity"] = 1000.0
state3["paused"] = True
state3["pause_reason"] = "daily loss limit"
ok, why = T.risk_gate(settings, state3, 1000.0, "paper")
assert ok and not state3["paused"], (ok, why, state3["paused"])

state4 = T.fresh_state(settings)
state4["peak_equity"] = 1000.0
state4["paper_equity"] = 700.0
state4["day"] = T.datetime.now(T.timezone.utc).strftime("%Y-%m-%d")
state4["day_start_equity"] = 700.0
s_latch = dict(settings, drawdown_pause=True)
ok, why = T.risk_gate(s_latch, state4, 700.0, "paper")
assert not ok and state4["paused"] and state4["pause_reason"] == "max drawdown"

# the target profile disables the latch: a 30% drawdown must not pause entries
state4b = T.fresh_state(dict(settings, drawdown_pause=False))
state4b["peak_equity"] = 1000.0
state4b["paper_equity"] = 700.0
state4b["day"] = T.datetime.now(T.timezone.utc).strftime("%Y-%m-%d")
state4b["day_start_equity"] = 700.0
ok, why = T.risk_gate(dict(settings, drawdown_pause=False), state4b, 700.0,
                      "paper")
assert ok and not state4b["paused"], (ok, why, state4b["paused"])
print("risk gate ok: daily reset + optional drawdown latch")

os.remove(T.STATE_FILE)
print("ALL TRADER TESTS PASSED")

# stale-data guard: live/testnet must not act on old local CSV fallback
_now = int(T.time.time() * 1000)
assert T.data_is_fresh([{"ts": _now - T.BAR_MS}], 180)
assert not T.data_is_fresh([{"ts": _now - 10 * T.BAR_MS}], 180)
assert T.data_is_fresh([{"ts": _now - 10 * T.BAR_MS}], 0)
print("stale-data guard ok")
