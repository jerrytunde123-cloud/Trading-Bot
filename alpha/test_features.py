"""Smoke + no-lookahead tests for alpha features."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import features as F

d = F.load_pair("BTCUSDT", 60)
f = F.add_features(d, htf_min=240)
print("bars", len(d["c"]), "htf bias counts",
      f.htf_bias.count(1), f.htf_bias.count(-1), f.htf_bias.count(0))
print("fng last", f.fng[-1], "rvol last", round(f.rvol[-1], 2))

for name in ("sr", "trendline", "ob", "fvg", "sweep", "sr_ob", "all"):
    sig = F.strategy_signals(name, d, f, {"bias": "htf"})
    print(f"{name:<10} signals={sum(1 for x in sig if x)} "
          f"long={sum(1 for x in sig if x == 1)} short={sum(1 for x in sig if x == -1)}")

# no-lookahead: truncating the future must not change a bar's trigger
for fn_name, fn in (
    ("ob", lambda dd, ff: F.order_block_triggers(dd, ff)),
    ("fvg", lambda dd, ff: F.fvg_triggers(dd, ff)),
    ("sweep", lambda dd, ff: F.sweep_triggers(dd, ff)),
    ("pullback", lambda dd, ff: F.pullback_triggers(dd, ff)),
    ("breakout", lambda dd, ff: F.breakout_triggers(dd, ff)),
):
    full = fn(d, f)
    idxs = [i for i in range(300, len(d["c"])) if full[i]][:6]
    idxs += list(range(400, len(d["c"]) - 100, 997))
    for i in idxs:
        dd = {k: d[k][:i + 1] for k in ("ts", "o", "h", "l", "c", "v")}
        ff = F.add_features(dd, htf_min=240)
        part = fn(dd, ff)
        assert part[i] == full[i], (fn_name, i, full[i], part[i])
    print(f"{fn_name} no-lookahead ok ({len(idxs)} checks)")

# HTF bias no-lookahead
for i in (500, 1500, 3000):
    dd = {k: d[k][:i + 1] for k in ("ts", "o", "h", "l", "c", "v")}
    ff = F.add_features(dd, htf_min=240)
    assert ff.htf_bias[i] == f.htf_bias[i], (i, ff.htf_bias[i], f.htf_bias[i])
print("htf bias no-lookahead ok")
print("ALL FEATURE TESTS PASSED")

# regression: make_cfg must pass exit settings through to the engine
import backtest as B
_c = B.make_cfg({"atr_mult": 2.0, "rr": 5.0, "trail_atr": 2.0,
                  "be_at": 0.5, "partial_at": 0.02, "timeout_bars": 42})
assert _c.trail_atr == 2.0, "trail_atr not forwarded"
assert _c.be_at == 0.5, "be_at not forwarded"
assert _c.rr == 5.0 and _c.timeout_bars == 42
print("make_cfg passthrough ok")
