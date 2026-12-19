"""Walk-forward sanity: IS-optimal cell vs OOS; plus 2021-2026-only trade stats."""
import os, sys, statistics
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as B, engine as E
import research_exit as R

R.load()
RAW, P0 = R.RAW, R.CFG0
SPLIT = B.SPLIT_TS
T2021 = 1609459200000

def sigs_for(thr):
    sigs = {}
    for sym, r in RAW.items():
        sig = [None] * len(r["d2"]["ts"])
        for row in r["rows"]:
            if row["base"] and (thr is None or row["rvol"] >= thr):
                sig[row["i"]] = row["side"]
        sigs[sym] = sig
    return sigs

def stats(tr, cfg, t0=0, t1=10**15):
    v = [t for t in tr if t0 <= t["ts"] < t1]
    if not v: return None
    m = E.metrics(v, cfg, 1)
    return dict(n=m["n"], wr=m["wr"], avgR=m["avg_R"], pf=m["pf"], sumR=m["avg_R"]*m["n"])

rows=[]
for thr in (None, 1.0, 1.1, 1.2, 1.3, 1.4):
    for bars, mfe in [(0,None),(36,1.25),(36,1.5),(36,1.75),(36,2.0),(42,1.5),(42,1.75),(42,2.0)]:
        p=dict(P0)
        if bars: p.update({"early_exit_bars":bars,"early_exit_if_mfe_below":mfe})
        cfg=B.make_cfg(p)
        tr=[]
        for sym,r in RAW.items():
            tr += R.simulate_ext(r["d2"], sigs_for(thr)[sym], p)
        is_=stats(tr,cfg,0,SPLIT); oos=stats(tr,cfg,SPLIT); full=stats(tr,cfg); after21=stats(tr,cfg,T2021)
        rows.append((thr,bars,mfe,is_,oos,full,after21))

print("=== IS (2020-2024) ranking by sumR (top 12) ===")
for thr,bars,mfe,is_,oos,full,a21 in sorted([r for r in rows if r[1]], key=lambda r:-r[3]['sumR'])[:12]:
    print(f"thr={thr} e{bars}/{mfe}: IS n{is_['n']} WR{is_['wr']:.1f} avgR{is_['avgR']:+.3f} sumR{is_['sumR']:+.0f} | "
          f"OOS n{oos['n']} WR{oos['wr']:.1f} avgR{oos['avgR']:+.3f} sumR{oos['sumR']:+.0f} | full sumR{full['sumR']:+.0f}")
print("\n=== IS ranking by WR (top 12) ===")
for thr,bars,mfe,is_,oos,full,a21 in sorted([r for r in rows if r[1]], key=lambda r:-r[3]['wr'])[:12]:
    print(f"thr={thr} e{bars}/{mfe}: IS WR{is_['wr']:.1f} avgR{is_['avgR']:+.3f} sumR{is_['sumR']:+.0f} | "
          f"OOS WR{oos['wr']:.1f} avgR{oos['avgR']:+.3f} sumR{oos['sumR']:+.0f} | full WR{full['wr']:.1f} sumR{full['sumR']:+.0f}")

print("\n=== 2021-2026 only ===")
for thr,bars,mfe,is_,oos,full,a21 in rows:
    if (thr,bars,mfe) in [(None,0,None),(None,36,1.5),(None,36,2.0),(1.2,0,None),(1.2,36,1.5),(1.2,36,2.0)]:
        print(f"thr={thr} e{bars}/{mfe}: n{a21['n']} WR{a21['wr']:.1f} avgR{a21['avgR']:+.3f} PF{a21['pf']:.2f} sumR{a21['sumR']:+.0f}")
