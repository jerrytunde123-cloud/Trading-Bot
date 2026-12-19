"""Diagnostic: what separates winning from losing trades in the deployed
breakout strategy? Read-only research; does not touch production settings.
"""
import os
import sys
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backtest as B
import features as F

PAIRS = F.available_pairs()
BASE = {"bias": "htf", "htf": 240, "htf_mode": "cross", "htf_fast": 20,
        "htf_slow": 50, "atr_mult": 2.0, "rr": 10.0, "partial_at": 0.0,
        "partial_frac": 0.5, "trail_atr": 0.0, "be_at": 0.0,
        "timeout_bars": 84, "fee": 0.0006, "bk_look": 10, "bk_buf": 0.0,
        "vol_mult": 0.0, "fng": "none", "max_leverage": 3.0, "risk_frac": 0.015}
cfg = B.make_cfg(BASE)

rows = []
for s in PAIRS:
    d = F.load_pair(s, 120)
    f = F.add_features(d, htf_min=240, htf_mode="cross", htf_fast=20, htf_slow=50)
    sig = F.strategy_signals("breakout", d, f, BASE)
    d2 = dict(d); d2["_atr"] = f.atr; d2["_atr2"] = f.atr
    trs = B.E.simulate(d2, sig, cfg)
    o, h, l = d["o"], d["h"], d["l"]
    for t in trs:
        i = t["i_sig"]; entry = t["entry"]; side = t["side"]
        risk = abs(entry * t["sl_dist_pct"]) or 1e-9
        mfe = 0.0; mae = 0.0
        for j in range(t["i_entry"], t["i_exit"] + 1):
            if side == 1:
                mfe = max(mfe, (h[j] - entry) / risk)
                mae = min(mae, (l[j] - entry) / risk)
            else:
                mfe = max(mfe, (entry - l[j]) / risk)
                mae = min(mae, (entry - h[j]) / risk)
        ema_d = None
        if f.ema_trend[i] and f.atr[i]:
            ema_d = (f.close[i] - f.ema_trend[i]) / f.atr[i]
        dt = datetime.fromtimestamp(t["ts"] / 1000, timezone.utc)
        rows.append({
            "pair": s, "side": side, "R": t["R"], "net": t["net"],
            "reason": t["reason"], "bars": t["bars"], "ts": t["ts"],
            "hour": dt.hour, "dow": dt.weekday(),
            "adx": f.htf_adx[i], "rvol": f.rvol[i], "atr_pct": f.atr_pct[i],
            "rsi": f.rsi[i], "ema_d": ema_d, "bias": f.htf_bias[i],
            "mfe": mfe, "mae": mae,
        })

def stats(rs):
    if not rs:
        return None
    n = len(rs)
    wr = 100 * sum(1 for r in rs if r["R"] > 0) / n
    avg = sum(r["R"] for r in rs) / n
    gp = sum(r["R"] for r in rs if r["R"] > 0)
    gl = -sum(r["R"] for r in rs if r["R"] <= 0)
    pf = gp / gl if gl else 999
    return n, wr, avg, pf

def line(label, rs):
    s = stats(rs)
    if not s:
        print(f"  {label:<22} n=0"); return
    n, wr, avg, pf = s
    print(f"  {label:<22} n={n:<5} WR={wr:5.1f}%  avgR={avg:+.3f}  PF={pf:4.2f}")

def buckets(key, edges, fmt="{:.2f}"):
    print(f"\n== by {key} ==")
    for lo, hi in zip(edges[:-1], edges[1:]):
        rs = [r for r in rows if r[key] is not None and lo <= r[key] < hi]
        line(f"[{fmt.format(lo)},{fmt.format(hi)})", rs)

print(f"TOTAL trades: {len(rows)}")
print(f"overall: WR={stats(rows)[1]:.1f}%  avgR={stats(rows)[2]:+.3f}  PF={stats(rows)[3]:.2f}")

print("\n== by side ==")
line("LONG", [r for r in rows if r["side"] == 1])
line("SHORT", [r for r in rows if r["side"] == -1])

print("\n== by pair ==")
for s in PAIRS:
    line(s, [r for r in rows if r["pair"] == s])

print("\n== exit reason ==")
for reason in sorted({r["reason"] for r in rows}):
    line(reason, [r for r in rows if r["reason"] == reason])

# how far did losers run before dying?
loss = [r for r in rows if r["R"] <= 0]
win = [r for r in rows if r["R"] > 0]
print("\n== max favourable excursion (MFE) in R ==")
for thr in (0.3, 0.5, 1.0, 1.5, 2.0, 3.0):
    nl = sum(1 for r in loss if r["mfe"] >= thr)
    print(f"  losers that reached +{thr:.1f}R before stopping: {nl}/{len(loss)} ({100*nl/len(loss):.0f}%)")
for thr in (1.0, 2.0, 3.0, 5.0, 10.0):
    nw = sum(1 for r in win if r["mfe"] >= thr)
    print(f"  winners that reached +{thr:.1f}R: {nw}/{len(win)} ({100*nw/len(win):.0f}%)")
print(f"  median winner MFE {statistics.median([r['mfe'] for r in win]):.2f}R, "
      f"median loser MFE {statistics.median([r['mfe'] for r in loss]):.2f}R")

buckets("adx", [0, 10, 15, 20, 25, 30, 100], "{:.0f}")
buckets("rvol", [0, 0.8, 1.0, 1.2, 1.5, 2.0, 100], "{:.1f}")
buckets("atr_pct", [0, 0.004, 0.006, 0.008, 0.010, 0.015, 1], "{:.3f}")
buckets("rsi", [0, 35, 45, 55, 65, 75, 100], "{:.0f}")
buckets("ema_d", [-100, -1.5, -0.5, 0, 0.5, 1.5, 100], "{:.1f}")
buckets("hour", list(range(0, 25, 3)), "{:.0f}")
buckets("dow", list(range(0, 8)), "{:.0f}")
