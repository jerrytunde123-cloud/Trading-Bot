"""Live/backtest signal parity.

The backtest builds 1h candles by resampling 15m data; the live bot builds them
directly from 1h candles. They must produce identical features and signals on
the overlapping tail, otherwise live entries would differ from what we tested.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backtest as B
import features as F
import trader as T

settings = T.load_settings()
p = settings["strategy"]

for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
    # backtest view: full history resampled from 15m at the configured TF
    d_bt = F.load_pair(sym, T.TF_MIN)
    f_bt = F.add_features(d_bt, htf_min=p["htf"], htf_mode=p["htf_mode"],
                          htf_fast=p["htf_fast"], htf_slow=p["htf_slow"])
    sig_bt = F.strategy_signals(p["family"], d_bt, f_bt, p)

    # live view: 1h candles aggregated from 15m exactly as _local_bars does
    bars = T._local_bars(sym)
    d_lv = {k: [b[k] for b in bars] for k in ("ts", "o", "h", "l", "c", "v")}
    f_lv = F.add_features(d_lv, htf_min=p["htf"], htf_mode=p["htf_mode"],
                          htf_fast=p["htf_fast"], htf_slow=p["htf_slow"])
    sig_lv = F.strategy_signals(p["family"], d_lv, f_lv, p)

    # align on timestamps
    idx_bt = {t: i for i, t in enumerate(d_bt["ts"])}
    checked = mism = bias_mism = sig_n = 0
    for j in range(len(d_lv["ts"]) - 600, len(d_lv["ts"])):
        i = idx_bt.get(d_lv["ts"][j])
        if i is None:
            continue
        checked += 1
        if sig_lv[j] != sig_bt[i]:
            mism += 1
        if f_lv.htf_bias[j] != f_bt.htf_bias[i]:
            bias_mism += 1
        if sig_bt[i]:
            sig_n += 1
    print(f"{sym}: bars={len(d_lv['ts'])} aligned={checked} "
          f"signal_mismatch={mism} bias_mismatch={bias_mism} "
          f"signals_in_tail={sig_n}")
    assert mism == 0, f"{sym}: {mism} signal mismatches"
    assert bias_mism == 0, f"{sym}: {bias_mism} bias mismatches"

print("PARITY OK")
