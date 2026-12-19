"""End-to-end tests for the alpha paper trader and risk gate."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import features as F
import trader as T
import backtest as B
import engine as E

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
settings_noearly = dict(settings, strategy=dict(p, early_exit_bars=0))
for k in range(1, 91):
    b = dict(bar)
    b["ts"] = bar["ts"] + k * T.BAR_MS
    T.manage_paper(settings_noearly, state2,
                   state2["positions"]["TESTUSDT"], [b])
    if "TESTUSDT" not in state2["positions"]:
        break
assert "TESTUSDT" not in state2["positions"], "timeout did not close"
assert k == 84, (k, "expected timeout at bar 84")
print(f"timeout ok: R={state2['stats']['total_r']:+.2f}")

# early exit: close a slow trade at bar 36 when MFE < 1.5R
state2b = T.fresh_state(settings_noearly)
settings_early = dict(settings_noearly, strategy=dict(
    p, early_exit_bars=36, early_exit_if_mfe_below=1.5))
pos2b = {"symbol": "EARLYUSDT", "side": 1, "side_name": "LONG",
         "entry": 100.0, "qty": 1.0, "sl": 90.0, "tp": 200.0,
         "risk_usd": 10.0, "atr": 5.0, "partial_done": False,
         "realized": 0.0, "entry_fee": 0.06, "fee": 0.0006,
         "risk_dist": 10.0, "mfe_r": 0.0,
         "entry_bar_ts": 1_700_000_000_000,
         "last_checked_ts": 1_700_000_000_000}
state2b["positions"]["EARLYUSDT"] = pos2b
for k in range(1, 37):
    b = {"ts": pos2b["entry_bar_ts"] + k * T.BAR_MS, "o": 100.0,
         "h": 104.0, "l": 99.0, "c": 99.5, "v": 1.0}
    T.manage_paper(settings_early, state2b, pos2b, [b])
    if k < 36:
        assert "EARLYUSDT" in state2b["positions"], (k, "closed too soon")
    else:
        assert "EARLYUSDT" not in state2b["positions"], "early exit missed"
# engine parity for the same early-exit path
d_early = {"ts": [pos2b["entry_bar_ts"] + k * T.BAR_MS for k in range(37)],
           "o": [100.0] * 37, "h": [104.0] * 37, "l": [99.0] * 37,
           "c": [99.5] * 37, "v": [1.0] * 37,
           "_atr": [5.0] * 37, "_atr2": [5.0] * 37}
tr_early = E.simulate(d_early, [1] + [None] * 36,
                      B.make_cfg(dict(p, partial_at=0, trail_atr=0,
                                      be_at=0, timeout_bars=84,
                                      early_exit_bars=36,
                                      early_exit_if_mfe_below=1.5)))
assert len(tr_early) == 1 and tr_early[0]["reason"] == "EARLY"
assert tr_early[0]["bars"] == 36, tr_early[0]["bars"]
early_r = state2b["stats"]["total_r"]
assert abs(early_r - tr_early[0]["R"]) < 0.01, (early_r, tr_early[0]["R"])
print(f"early exit ok: bar 36, paper {early_r:+.4f}R "
      f"engine {tr_early[0]['R']:+.4f}R")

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

# partial exit + break-even parity: paper trader vs backtest engine
p_part = dict(p)
p_part.update({"atr_mult": 2.0, "rr": 10.0, "partial_at": 0.075,
               "partial_frac": 0.15, "be_buffer": 0.0012,
               "timeout_bars": 96, "fee": 0.0006})
settings_p = dict(settings, strategy=p_part, telegram_token="",
                  telegram_chat_id="")
T.LOG_FILE = os.path.join(T.HERE, "test_trader.log")
state6 = T.fresh_state(settings_p)
t0 = 1_700_000_000_000
synth = [
    {"ts": t0, "o": 99.0, "h": 100.5, "l": 98.5, "c": 100.0, "v": 1.0},
    {"ts": t0 + T.BAR_MS, "o": 100.0, "h": 107.5, "l": 99.9,
     "c": 104.0, "v": 1.0},
    {"ts": t0 + 2 * T.BAR_MS, "o": 104.0, "h": 105.0, "l": 100.1,
     "c": 100.5, "v": 1.0},
]
s6 = {"ts": t0, "side": 1, "atr": 5.0, "close": 100.0, "i": 0}
assert T.open_trade(settings_p, state6, "paper", None, "PARITYUSDT", s6, 1000.0)
for b in synth[1:]:
    if "PARITYUSDT" in state6["positions"]:
        T.manage_paper(settings_p, state6, state6["positions"]["PARITYUSDT"],
                       [b], None)
assert "PARITYUSDT" not in state6["positions"], "synthetic trade did not close"
d_syn = {k: [b[k] for b in synth] for k in ("ts", "o", "h", "l", "c", "v")}
d_syn["_atr"] = [5.0, 5.0, 5.0]
d_syn["_atr2"] = d_syn["_atr"]
sig_syn = [1, None, None]
cfg_syn = B.make_cfg(dict(p_part, risk_frac=settings_p["risk_pct"]))
tr_syn = E.simulate(d_syn, sig_syn, cfg_syn)
assert len(tr_syn) == 1 and tr_syn[0]["partial"]
paper_r = state6["stats"]["total_r"]
assert abs(paper_r - tr_syn[0]["R"]) < 0.01, (paper_r, tr_syn[0]["R"])
print(f"partial/BE parity ok: paper {paper_r:+.4f}R engine {tr_syn[0]['R']:+.4f}R")

# portfolio ordering: a trade that enters and stops out on the same bar must
# still be counted (old event sort processed the exit before its entry).
d_pf = {"ts": [1_700_000_000_000, 1_700_000_000_000 + T.BAR_MS,
               1_700_000_000_000 + 2 * T.BAR_MS]}
t_pf = {"ts": d_pf["ts"][1], "i_exit": 1, "net": -0.01, "R": -1.0,
        "sl_dist_pct": 0.01}
pf = B.portfolio({"PFUSDT": (d_pf, [t_pf])}, B.make_cfg(p),
                 d_pf["ts"][0], d_pf["ts"][2] + 1)
assert pf["n"] == 1 and abs(pf["final"] - 990.0) < 1e-9, pf
print("portfolio same-bar ordering ok")

os.remove(T.STATE_FILE)
print("ALL TRADER TESTS PASSED")

# stale-data guard: live/testnet must not act on old local CSV fallback
_now = int(T.time.time() * 1000)
assert T.data_is_fresh([{"ts": _now - T.BAR_MS}], 180)
assert not T.data_is_fresh([{"ts": _now - 10 * T.BAR_MS}], 180)
assert T.data_is_fresh([{"ts": _now - 10 * T.BAR_MS}], 0)
print("stale-data guard ok")
