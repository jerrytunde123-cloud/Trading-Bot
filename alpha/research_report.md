# Alpha intraday bot — research report

> **Update 2026-12-09:** the deployed profile is now the **2h breakout system in
> §10**, not the 1h order-block system in §§1–9. Sections 1–9 are kept as the
> history of the first research phase. Section 10 contains a correction to the
> exit engine, the rolling 6-month evidence, and the honest feasibility math for
> the +$500/6-months target.

**Date:** 2026-12-09
**Data:** Binance 15m klines resampled to 30/60/120/240m, 8 complete pairs
(BTC, ETH, SOL, BNB, XRP, DOGE, ADA, AVAX), 2020-09 → 2026-12.
**Split:** train < 2025-01-01, out-of-sample test ≥ 2025-01-01, recent window
≥ 2025-07-01.
**Costs:** 0.06% per side (taker + slippage). Entries at next-bar open.
**Sentiment:** Alternative.me Fear & Greed daily history (2018→now).

> This report is deliberately pessimistic. A configuration is only recommended
> if it survives out-of-sample data, several pairs, and nearby parameter values.
> Full-period and portfolio returns are path-dependent and are **not** forecasts.

## 1. What was tested

Every family was first scanned on BTC across 30m / 1h / 2h / 4h with a common
exit (2×ATR stop, 2.5R target, partial + break-even):

| Family | 30m | 1h | 2h | 4h |
|---|---|---|---|---|
| S/R touch | negative | negative | ~flat | slightly negative |
| Trendline touch | negative | negative | negative | negative |
| Order blocks | negative | ~flat | negative | negative |
| Fair value gaps | negative | negative | negative | negative |
| Liquidity sweep | negative | negative | mixed | mixed |
| Trend pullback | — | negative | mixed | — |
| Breakout | — | negative | negative | — |

With generic exits, **intraday signal families were not profitable** after
costs. Two things changed that:

1. **Higher-timeframe direction filter.** Bucketing every trade showed volume,
   Fear & Greed, ADX and hour-of-day added little, while HTF trend alignment was
   the one consistent separator. A 4h EMA(20/50) cross was the best direction
   model.
2. **Longer targets and a time stop.** Moving to 3R with a 24-bar maximum hold
   let the few good order-block entries pay for the losers.

The search then narrowed to 1h order blocks + 4h cross bias and a 2h pullback /
2h S/R alternative. 480 configurations were evaluated on BTC, then finalists
were re-run on all 8 pairs, per year, and as a portfolio.

## 2. Finalist comparison (pooled across 8 pairs)

`avgR` is expectancy in units of initial risk. `PF` is profit factor.
`pos` counts pairs with positive total R.

| Config | Train n / avgR | Test n / avgR / PF | Window n / avgR / PF | pos test | pos window | hold |
|---|---|---|---|---|---|---|
| **1h OB, 4h cross 20/50, 3R, 18-bar hold** | 727 / −0.063 | 326 / **+0.094** / 1.16 | 246 / **+0.134** / 1.41 | 6/8 | 7/8 | ~13h |
| 1h OB, 4h cross 12/26, 2.5R | 777 / −0.072 | 343 / +0.043 / 1.07 | 259 / +0.037 / 1.13 | 6/8 | 6/8 | ~14h |
| 2h pullback, 4h cross 20/50, 2.5R | 1470 / +0.043 | 693 / +0.025 / 1.02 | 529 / −0.012 / 0.96 | 5/8 | 5/8 | ~28h |
| 2h S/R, 3R | 2093 / +0.026 | 1081 / +0.029 / 1.00 | 831 / +0.074 / 1.09 | 5/8 | 7/8 | ~60h |
| 2h liquidity sweep, 3R | 1205 / +0.006 | 594 / −0.089 / 0.77 | 449 / −0.133 / 0.70 | 3/8 | 0/8 | ~31h |

**Selected: 1h order blocks + 4h EMA(20/50) cross, 3R, 18-bar max hold.**
It has the strongest recent-window expectancy, the best risk-adjusted
portfolio result, and a holding time that is intraday-to-overnight (not swing).

## 3. Selected config — per pair (out-of-sample, 2025+)

Total R per pair (n trades):

| BTC | ETH | SOL | BNB | XRP | DOGE | ADA | AVAX |
|---|---|---|---|---|---|---|---|
| +3.8 (42) | −7.3 (61) | +1.3 (48) | +14.5 (37) | −4.3 (36) | +3.0 (36) | +13.6 (32) | +6.1 (34) |

Six of eight pairs are positive. **ETH and XRP are the weak pairs**; a
conservative deployment would trade the other six or paper-trade ETH/XRP.

By calendar year (pooled avgR / n):

| 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| −0.035 / 165 | +0.035 / 162 | −0.146 / 202 | −0.080 / 198 | +0.106 / 163 | +0.083 / 163 |

This is the honest weak spot: the edge is **regime dependent** and was negative
through the 2023–24 chop. It is not a "works every year" system.

## 4. Portfolio simulation

3 concurrent positions, 1% risk per trade, 20% latched drawdown brake,
chronological entries, fees included:

| Period | Return | Max drawdown | Trades |
|---|---|---|---|
| 2025-01 → now | +38.4% | 17.1% | 309 |
| 2025-07 → now | +40.2% | 17.1% | 231 |

The brake is latching in the engine, so these returns are path-dependent. Do not
read them as expected annual returns.

## 5. Parameter sensitivity

Around the selected config (see `sensitivity.log`):

| Variant | Test avgR | Test PF | Window avgR | pos test | pos window |
|---|---|---|---|---|---|
| baseline | +0.091 | 1.11 | +0.119 | 5/8 | 6/8 |
| RR 2.5 | +0.073 | 1.09 | +0.105 | 5/8 | 6/8 |
| RR 3.5 | +0.096 | 1.11 | +0.124 | 6/8 | 6/8 |
| ATR 1.5 | +0.008 | 0.98 | +0.055 | 4/8 | 5/8 |
| ATR 2.5 | +0.089 | 1.15 | +0.113 | 6/8 | 6/8 |

The edge is stable for RR 2.5–3.5, ATR 2.0–2.5 and 18–36 bar holds, and decays
with a tighter 1.5×ATR stop (stopped out by noise). This is a good sign that the
result is not a single lucky parameter point. The selected 18-bar hold gives
test +0.094 / window +0.134 with 7/8 pairs positive in-window and a 17.1%
portfolio drawdown (vs 19.3% at 24 bars). The remaining variants are in
`sensitivity.log`.

## 6. Why not the other families?

* **2h S/R** has the best cross-year stability and the most positive pairs in
  the recent window, but holds ~60h (swing-like) and its portfolio return is
  hurt by the 3-position cap when many pairs signal at once.
* **2h pullback** is positive in 4 of 6 calendar years but negative in the
  recent window and worse than the selected config out of sample.
* **Liquidity sweeps / FVG / breakouts / trendlines** were negative out of
  sample after costs. They remain available in `features.py` for future work
  but are not enabled.

## 7. Honest limitations

1. **Regime dependence.** Negative in 2023–24. A long choppy period would hurt.
2. **Small out-of-sample sample.** 315 test trades across 8 pairs; per-pair
   results are noisy (ETH −11R, BNB +16R).
3. **Costs and slippage.** 0.06%/side is assumed; worse fills reduce the edge
   quickly because average win is only ~+0.09R per trade.
4. **Selection risk.** The config was chosen after evaluating many variants.
   Train expectancy is slightly negative, so the positive test is partly a
   recent-regime effect, not a proven all-weather edge.
5. **Sentiment not used in the chosen config.** Fear & Greed is available and
   tested, but did not improve out-of-sample expectancy enough to justify the
   extra data dependency. News sentiment is not historically backtestable here.
6. **Portfolio cap.** Results depend on which of several simultaneous signals
   gets the 3 slots; the simulator uses chronological order.
7. **No funding costs** are modelled (perp funding is usually small intraday but
   non-zero).

## 8. Deployment recommendation

1. Run `trader.py --loop` in **paper** mode for at least 4–8 weeks.
2. Compare live paper fills/signals with `test_parity.py` and the backtest.
3. If paper matches, move to **testnet** with keys (`paper: false`,
   `testnet: true`, `trading_enabled: true`).
4. Only then consider live. For the first live capital, use
   `settings_safe.json` (1% risk, 20% latch) or start the target profile at
   0.5% risk and raise it slowly. The deployed 1.5% profile deliberately has the
   latch off; do not enable it live until you have seen its real drawdown
   behaviour. Keep the `STOP` file.

Do not enable live trading on the strength of a backtest alone.

## 9. $1,000 live-style run: 2026-05-01 → 2026-12-08

Requested check: start with a **$1,000** account on 1 May 2026, 1% risk per
trade, max 3 positions, 3× leverage cap, 0.06%/side fees, 18-bar time stop,
latched 20% drawdown brake (the live settings). Data available through
2026-12-08 10:00 UTC.

| Metric | Result |
|---|---|
| Start | $1,000.00 |
| Final | **$1,073.63** |
| **Yield** | **+7.36%** |
| Max drawdown | 17.10% |
| Trades | 108 |
| Win rate | 49.1% (53W/55L) |
| Expectancy | +0.068R/trade |
| Signals skipped (max positions) | 10 |

Monthly realized PnL / equity:

| May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---|---|---|---|---|---|---|---|
| +$1 | +$165 | −$58 | −$49 | +$6 | −$22 | −$1 | +$32 |
| $1,001 | $1,166 | $1,108 | $1,059 | $1,065 | $1,043 | $1,042 | $1,074 |

Per pair (n / $): BTC 13/+35, BNB 10/+23, ETH 25/+25, DOGE 13/+10,
ADA 6/+3, AVAX 9/+2, SOL 19/−1, XRP 13/−23.

Risk sensitivity (same signals, no brake):

| Risk/trade | Final | Yield | Max DD |
|---|---|---|---|
| 0.5% | $1,039.78 | +3.98% | 8.8% |
| 1.0% | $1,073.63 | +7.36% | 17.1% |
| 2.0% | $1,119.15 | +11.92% | 32.1% |

The 20% brake never triggered (realized DD peaked at 17.1%), so the result is
identical with and without it. Annualised, +7.36% over 221 days is roughly
**+12%** (simple), not a forecast.

**Important:** this window was part of the 2025-07+ period used to *select* the
config, so it is not a clean out-of-sample test. It is an illustration of what
the live logic would have produced, not proof of future returns. Daily-loss
pauses and funding are not modelled, and the data ends 2026-12-08.


## 10. Deep research for +$500 per 6 months (2026-12-09)

### 10.1 The feasibility problem

+$500 on $1,000 in 6 months is **+50%**, roughly 125% annualised. At 1% risk per
trade, compounding needs about **41R** over the half-year. With ~125 trades per
6 months that requires **avgR ≈ +0.33**. The 1h order-block system in §9 had
avgR +0.068 and made only +7.4%; it cannot get there by sizing alone.

The 2h breakout system below has test avgR **+0.196** (2025+) and recent avgR
**+0.285** (2025-07+), so +50% is achievable in strong-trend regimes, but it is
not the median outcome.

### 10.2 Bug found in the exit research

`backtest.make_cfg()` did not pass `trail_atr` or `be_at` through to
`engine.Cfg`. Every earlier "trailing stop" variant therefore ran with **no
trailing at all**; it was really "hold to a 50R target or time stop". That is
why 2×ATR and 3×ATR trailing produced identical rows. The fix is one line in
`backtest.py`; all numbers below use the corrected engine. The deployed profile
sets `trail_atr: 0`, so live behaviour now matches what was tested.

### 10.3 Corrected exit comparison (2h, look 10, 8 pairs, 1% risk)

| Exit | Test avgR | Recent avgR | May–Dec 2026 | DD | n | Median 6mo | Worst 6mo | ≥$500 | Top-8 share |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fixed 3R (old live) | +0.034 | +0.054 | +62.8% | 16.9% | 338 | +12.8% | −22.3% | 7/67 | — |
| hold 7d, no partial | **+0.196** | **+0.285** | **+110.9%** | 18.1% | 153 | **+34.2%** | −20.7% | **25/67** | 98% |
| hold 7d, partial 1R | +0.075 | +0.119 | +80.0% | **8.7%** | 197 | +18.9% | −20.8% | 10/67 | 70% |
| hold 7d, partial 2R | +0.104 | +0.135 | +65.2% | 14.0% | 166 | +23.1% | −20.1% | 8/67 | — |
| trail 2×ATR | +0.069 | +0.086 | +54.7% | 16.4% | 379 | +5.5% | −20.6% | 3/67 | — |
| trail 3×ATR | +0.127 | +0.143 | +101.9% | 18.3% | 253 | +20.9% | −21.9% | 13/67 | — |
| trail 2×ATR + 1R partial | +0.030 | +0.047 | +44.4% | 12.9% | 380 | +2.0% | −20.8% | 2/67 | — |
| trail 3×ATR + 1R partial | +0.052 | +0.076 | +73.9% | 13.0% | 267 | +10.5% | −20.7% | 5/67 | — |

True ATR trailing **hurts** this system: it cuts the few large trend runners
that pay for all the small losses. The edge is the time-based hold, not a tight
trail.

### 10.4 Timeframe / hold grid (corrected engine)

| TF | Look | Hold | Partial | Test avgR | Recent avgR | Positive pairs | May–Dec | DD | Median 6mo | ≥$500 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **2h** | **10** | **7d** | **0** | **+0.196** | **+0.285** | **8/8** | **+110.9%** | 18.1% | **+34.2%** | **25/67** |
| 4h | 10 | 7d | 0 | +0.159 | +0.224 | 8/8 | +58.3% | 16.3% | +22.8% | 7/67 |
| 2h | 10 | 7d | 1R | +0.075 | +0.119 | 8/8 | +80.0% | 8.7% | +18.9% | 10/67 |
| 1h | 40 | 7d | 1R | +0.052 | +0.079 | 5/8 | +103.9% | 16.0% | +17.4% | 12/67 |
| 4h | 10 | 7d | 1R | +0.088 | +0.086 | 8/8 | +22.6% | 11.8% | +14.1% | 2/67 |
| 1h | 20 | 7d | 1R | +0.042 | +0.082 | 5/8 | +117.2% | 18.9% | +5.6% | 11/67 |

The 1h variants can produce a big single window but are weaker out-of-sample and
positive on fewer pairs. The 2h/10-bar version is the most consistent.

### 10.5 Rolling 6-month windows (67 overlapping windows, 2021–2026)

Safe 1% profile: 2h breakout, 7-day hold, no partial, 1% risk, 3 positions,
20% latched drawdown brake. (The deployed target profile uses 1.5% and no latch;
its numbers are in §10.8.)

* Median **+34.2%**, mean +40.9%, best +174.6%, worst **−20.7%**.
* Median max drawdown **18.4%**, worst 21.8%.
* Windows returning **≥ +$500**: **25/67 (37%)**.
* Six-month halves: 2021 +101.9% / +83.8%, 2022 +38.3% / −0.7%,
  2023 +53.4% / +57.0%, 2024 +69.2% / +62.4%, 2025 +7.8% / +37.2%,
  2026 +27.8% / **+80.4%**.
* By-year avgR: 2021 +0.53, 2022 +0.28, 2023 +0.32, 2024 +0.21,
  2025 +0.10, 2026 +0.31 — positive every year, but weakest in 2025.

Balanced profile (partial at 1R): median +18.9%, median DD 14.2%, ≥$500 in
10/67 windows, 8/8 pairs positive out-of-sample, and the best drawdown control
(8.7% in May–Dec).

### 10.6 Risk policy: why the 20% latch caps the target

The latched 20% drawdown brake stops new entries permanently after a 20%
drawdown. That is safe, but it makes higher per-trade risk counter-productive:
the account hits the brake and then stops compounding.

| Risk | Policy | Median 6mo | Median DD | Worst DD | ≥$500 | Recent 6mo |
|---:|---|---:|---:|---:|---:|---:|
| 1.0% | latch (safe) | +34.2% | 18.4% | 21.8% | 25/67 | +80.4% |
| 1.0% | no brake | +39.9% | 18.4% | 28.2% | 27/67 | +80.4% |
| 1.5% | latch | +7.4% | 21.2% | 23.5% | 14/67 | +26.4% |
| 1.5% | no brake | **+55.4%** | **26.4%** | **39.5%** | **35/67** | **+117.1%** |
| 2.0% | no brake | +66.7% | 33.8% | 49.2% | 37/67 | +148.6% |

So the target is a **risk decision**, not just a strategy decision:

* **Safe (1%, latch):** median ≈ +$342 per 6 months, 37% of windows ≥$500,
  worst 6-month ≈ −21%, drawdown capped near 20%. The most recent 6 months made
  **+$1,109**.
* **Deployed target (1.5%, no latch):** median ≈ +$554 per 6 months, 52% of
  windows ≥$500, but median drawdown ≈ 26% and worst ≈ 40%. This is the only
  setting tested that clears $500 in the *median* half-year, and it deliberately
  gives up the 20% capital-preservation rule.
* **Maximum (2%, no latch):** median ≈ +$667, but median DD ≈ 34% and worst
  ≈ 49%. Not recommended.

### 10.7 $1,000 result, safe 1% profile (May–Dec 2026)

| Metric | Result |
|---|---:|
| Start | $1,000.00 |
| Final | **$2,108.65** |
| Yield | **+110.9%** |
| Max drawdown | 18.1% |
| Trades | 153 (187 signals skipped by the 3-position cap) |
| Win rate | 30.1% |
| Expectancy | +0.630R/trade |
| Top-8 trades | **98% of total R** |

Monthly path: May −$63, Jun +$256, Jul −$157, Aug +$524, Sep −$36, Oct +$20,
Nov +$287, Dec +$279. Per pair: BTC +245, SOL +306, ETH +165, ADA +166, AVAX +188,
XRP +101, DOGE −18, BNB −44.

**This is a low-win-rate trend-following profile.** Most trades lose ~1R; a
handful of multi-R runners pay for everything. It is genuinely capable of
+$500–$1,100 in a trending half-year, but it will also have flat or negative
half-years when trends fail. It is not a fixed monthly income stream.

### 10.8 $1,000 result, deployed 1.5% target profile (May–Dec 2026)

| Metric | Result |
|---|---:|
| Start | $1,000.00 |
| Final | **$2,704.14** |
| Yield | **+170.4%** |
| Max drawdown | **26.2%** |
| Trades | 153 (187 signals skipped by the 3-position cap) |
| Win rate | 30.1% |
| Expectancy | +0.630R/trade |
| Top-8 trades | **98% of total R** |

Monthly path: May −$96, Jun +$380, Jul −$248, Aug +$746, Sep −$77, Oct +$26,
Nov +$479, Dec +$495. Per pair: BTC +361, SOL +455, ETH +223, ADA +267, AVAX +322,
XRP +170, DOGE −33, BNB −62.

Across the full rolling sample the 1.5%/no-latch profile has median **+55.4%**,
35/67 windows ≥$500, median DD 26.4%, worst DD 39.5%, worst 6-month −27.2%.
This is the profile the user selected: it targets +$500 per 6 months but accepts
materially deeper drawdowns than the safe profile.

### 10.9 Risk sizing and target: 10R, 1.5% vs 2.5%

A later pass replaced the distant 50R target with a **10R target** (still lets
winners run, but banks the occasional strong trend rather than relying only on
the 7-day time stop) and tested a higher-risk variant. Disjoint **calendar
half-years** (2021 H1 → 2026 H2, each starting fresh at $1,000):

| Profile (3 positions, no latch) | Median | Mean | Worst half | Median DD | Worst DD | Losing halves |
|---|---:|---:|---:|---:|---:|---:|
| 1.5% / 50R | +81.6% | +79.2% | −4.7% | 26.2% | 39.5% | 1/12 |
| **1.5% / 10R** | **+90.4%** | +85.1% | **−4.1%** | 27.4% | **37.7%** | **1/12** |
| 2.5% / 50R | +134.8% | +122.9% | −17.2% | 40.0% | 57.5% | 2/12 |
| **2.5% / 10R** | +138.6% | +140.8% | −16.4% | 41.9% | 55.4% | 1/12 |
| 3.0% / 50R | +151.7% | +139.2% | −24.9% | 46.0% | 64.5% | 2/12 |

The 10R target dominates 50R at the same risk (slightly higher median, lower
worst drawdown, same or better losing-half count). 2.5% roughly **doubles the
median return but also roughly doubles the drawdown**; it is a pure leverage
dial, not a free improvement. 2 positions and 3.0% were both rejected: on
disjoint halves 2 positions gives up return without cutting the worst tail, and
3.0% adds only ~+17pp of median for a 64.5% worst drawdown.

Note the honesty caveat: these calendar halves are boundary-aligned and are the
optimistic case. The rolling "start any month" test gives lower medians
(2.5%/3 ≈ +70%, 1.5% ≈ +55%) because more windows straddle the 2022 bear and
2025 chop. Both methods agree on the ranking.

A win-rate study (`winrate_research.py`) confirmed there is **no free lunch on
drawdown via win rate**: 1R partials lift win rate to ~53% but roughly halve the
median return, and higher win-rate filters (ADX, volume, strong-close) either
reduce profit or raise drawdown. The one near-free tweak is the 10R target.

### 10.11 EMA-distance + weekday entry filter (applied)

A deeper screen (`deep_screen.py`, `deep_screen2.py`, `deep_validate.py`,
`deep_final.py`, `deep_robust.py`) over ~50 variants found the one upgrade that
raises win rate **without** lowering profit: require the breakout close to be at
least **1.0×ATR away from the 4h trend EMA**, and **skip Monday/Sunday UTC**
entries.

| Metric | Before | After |
|---|---:|---:|
| Trades | 3080 | 2700 |
| Win rate | 26.3% | **28.4%** |
| Avg R | +0.235 | **+0.326** |
| OOS (test) win rate | — | **31.2%** |
| OOS avg R | — | **+0.386** |
| May–Dec 2026 | +162% | **+266%** (21% DD) |
| Rolling 6M median | +56.6% | **+65.4%** |
| Rolling windows ≥ +$500 | 37/67 | **41/67** |
| Median drawdown | 26.4% | 25.8% |
| Calendar halves median | +90.4% | +91.0% |

It held in **all 8 pairs** out of sample and the 1.0×ATR threshold was stable
across 0.8–1.2. Rejected variants: a 10–15% partial at 4R (WR 30.0% but May
profit falls to ~+254%), and a 2.2×ATR stop (WR 30.9% but worst half −16.9%).

### 10.10 Current deployment

* `settings.json` — deployed **target** profile: 2h breakout, **1.5% risk**,
  **10R target**, **EMA-distance + weekday filter**, no partial, no trailing,
  84-bar (7d) time stop, **20% drawdown latch disabled**
  (`drawdown_pause: false`), paper mode.
* `settings_target25.json` — same strategy at **2.5% risk**, running as a second
  paper bot (`state_target25.json`, `trader_target25.log`) for head-to-head
  comparison; signal alerts off to avoid duplicate Telegram messages.
* `settings_safe.json` — same signals at 1% risk with the 20% latch enabled.
* `settings_balanced.json` — same signals with a 1R partial and break-even;
  lower return, much lower drawdown.
* `settings_live.json` / `settings_testnet.json` — 0.5% risk, 10R, filter,
  latch on, `trading_enabled: false`; enable only with keys and explicit opt-in.
* `settings_intraday.json` — the earlier 1h order-block config, kept for
  comparison.

Research scripts added: `calendar_halves.py`, `risk_25.py`, `risk_25_wr.py`,
`winrate_research.py`, `exit_compare.py`, `tf_hold_focus.py`,
`rolling_windows.py`, `portfolio_tuning.py`, `adaptive_risk.py`,
`filter_grid.py`, `final_report.py`, `final_target.py`, `deep_screen.py`,
`deep_screen2.py`, `deep_validate.py`, `deep_final.py`, `deep_robust.py`.

## 11. Win rate ≥ 50% deep dive (2026-12-18)

**Question:** can the deployed 2h breakout reach ≥50% win rate without giving
up profitability? **Short answer:** yes on win rate, no free lunch on profit.
Partial-profit exits mechanically convert small favourable moves into wins;
that raises hit rate but caps winners and lowers per-trade expectancy (avg R).
The best candidates still beat the baseline on the May–Dec 2026 window and on
profit factor/drawdown, but not on rolling-6-month median return.

**Method.** 8 pairs, 2021→2026 2h bars, deployed EMA-distance + weekday
filters, 0.06%/side fees, entry at next-bar open. Train < 2025, OOS ≥ 2025.
Swept 321 variants (`wr50_research.py`, `wr50_grid2.py`): partial fractions
10–75% at 0.25R–3R, fixed targets 1R–10R, stops 2–3.5×ATR, timeouts 12–168
bars. Paper/backtest break-even parity was aligned at `be_buffer = 0.0012`
before final validation (`wr50_be_check.py`). Finalists were checked OOS,
per-pair, disjoint calendar halves, every rolling 6-month window, 2× fee
stress (`f2WR`), and both 1.5%/2.5% risk profiles (`wr50_final.py`,
`wr50_profiles.py`).

| Candidate | WR | OOS WR | avgR | PF | f2WR | May–Dec 1.5% (DD) | May–Dec 2.5% (DD) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (no partial, 84b) | 28.4% | 31.2% | **+0.326** | 1.35 | 28.3% | +266.1% (21.5%) | +560.8% (33.4%) |
| **p10@0.75R T96** | **60.9%** | **63.1%** | +0.203 | 1.41 | **55.1%** | **+337.1% (20.3%)** | **+843.6% (31.8%)** |
| p15@0.75R T96 | 60.9% | 63.1% | +0.193 | 1.39 | **59.5%** | +317.0% (19.7%) | +786.1% (30.9%) |
| p10@1.0R T120 | 53.8% | 55.8% | **+0.254** | 1.44 | 52.4% | +302.0% (19.5%) | +715.8% (30.3%) |
| s2.5 p10@1.0R T120 | 54.1% | 55.9% | **+0.280** | **1.49** | 53.6% | +210.6% (14.9%) | +459.2% (23.9%) |
| s2.5 p10@0.75R T96 | 60.8% | 62.4% | +0.222 | 1.43 | 58.9% | +241.0% (**10.7%**) | +563.3% (**17.2%**) |
| s2.75 p10@0.75R T120 | 60.6% | 62.3% | +0.245 | 1.49 | 59.2% | +189.7% (8.4%) | +417.8% (13.7%) |

`pXX@LR` = take `XX%` of the position off at `L`R and move the stop to
break-even; `T` = time stop in 2h bars. `s2.5` = 2.5×ATR stop. All finalists
were positive OOS in **8/8 pairs**; all cleared ≥50% WR in the full sample and
OOS. `p10@0.75R T96` and `p10@1.0R T120` also improve the 2.5% profile's
May–Dec return and drawdown versus baseline.

**What gets given up (1.5% risk; rolling = every 6-month window, 67 windows):**

| Candidate | Calendar-half median / worst (neg halves) | Rolling 6M median | Rolling ≥+500 | Rolling worst | Worst rolling DD | Avg win R / tiny-win share |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | +91.0% / −8.1% (1) | **+65.4%** | **41/67** | **−8.1%** | 39.1% | +3.70R / 1.4% |
| p10@0.75R T96 | +59.5% / −5.4% (2) | +44.0% | 33/67 | −19.6% | 36.7% | +1.00R / 80.6% |
| p10@1.0R T120 | +52.2% / −12.1% (1) | +46.4% | 32/67 | −12.4% | 35.7% | +1.36R / 74.3% |
| s2.5 p10@1.0R T120 | +51.9% / **+2.7%** (0) | +42.0% | 29/67 | −18.0% | 32.3% | +1.39R / 68.0% |
| s2.5 p10@0.75R T96 | +59.8% / −3.7% (1) | +44.1% | 29/67 | −17.3% | 30.6% | +1.02R / 75.0% |

At 2.5% risk the rolling median still clears the original +50%/6M target for
all finalists (`p10@0.75R T96`: +61.5%, 38/67 ≥ +$500; `p10@1.0R T120`:
+66.0%, 40/67; baseline +98.3%, 51/67), but rolling hit rate and worst tails
are noticeably worse than baseline. At 1.5% risk the rolling median falls below
+50%/6M. High win-rate versions also get 80% of wins from tiny partial/BE
scratches (<0.1R), so fee stress matters: p10@0.5R drops below 50% OOS under
2× fees, while 15% partials and 0.75R/1.0R versions survive.

**Conclusion / recommendation.** There is no variant that keeps baseline avg R,
rolling median, and rolling tail while reaching ≥50% WR. If the priority is the
strongest recent-window result with a comfortable WR buffer, `p10@0.75R T96`
is the best all-round candidate (+337% vs +266% May–Dec at 1.5%, +844% vs
+561% at 2.5%, lower DD, 60.9% WR, fee-stress WR 55.1%, 8/8 pairs OOS), at the
cost of avg R +0.203 vs +0.326 and lower rolling-6M median (+44% vs +65% at
1.5%). `p10@1.0R T120` is the more conservative pick if preserving per-trade
edge and rolling worst-case matters more (avg R +0.254, PF 1.44, rolling worst
−12.4% vs −19.6%, WR 53.8%). `s2.5 p10@0.75R T96` is the risk-adjusted pick
(DD 10.7%/17.2%, half-year worst −3.7%) but absolute May–Dec return is slightly
below baseline at 1.5% risk. Both live paper bots were left on the baseline
while this choice is open.

**Operational resilience added the same day:** `watchdog.sh` checks both paper
bots every 30s and relaunches missing profiles (tested with SIGTERM/SIGKILL);
`.termux/boot/start-alpha.sh` starts it on boot. `trader.py` now falls back
from Bybit public klines to Binance public klines
(`data-api.binance.vision` first, then `api.binance.com`, paginated) before
using stale local CSVs. Both bots survived a live Bybit timeout during the
first fallback cycle and opened/managed paper trades from Binance data.

### 11.1 Broad calendar half-year check, 2020–2026 (`wr50_halves_all.py`)

The local CSVs start 2021-01-01, so 2020 was backfilled into a **separate**
directory `bot_work/data_ext` from Binance Vision monthly 15m archives (main
data/bots unchanged). Caveats: in 2020 SOL starts 2020-08-11 and AVAX
2020-09-22, so 2020 H1 is a 6-pair universe and 2020 H2 expands to 8; 2026 H2
is through 2026-12-08 (`*`). Adding 2020 history also warms the indicators for
2021 H1 (baseline +295.7% vs +180.1% when data began 2021-01-01); 2021 H2
onward is unchanged. Each half starts fresh at $1,000, 3 positions max, no
latch.

Summary over all 14 calendar half-years:

| Candidate | WR | 1.5% median | 1.5% mean | 1.5% worst | 1.5% maxDD | Beats base | 2.5% median | 2.5% mean | 2.5% worst | 2.5% maxDD | Beats base |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 28.4% | **+106.2%** | **+104.9%** | −8.1% | 37.7% | — | **+180.8%** | **+190.1%** | −20.4% | 55.2% | — |
| p10@0.5R T120 | 68.4% | +65.6% | +77.8% | −29.6% | 40.1% | 3/14 | +109.5% | +156.9% | −48.0% | 58.4% | 3/14 |
| **p10@0.75R T96** | **60.9%** | **+70.8%** | **+82.1%** | −5.4% | 31.7% | 3/14 | **+112.8%** | **+154.5%** | −15.4% | 47.2% | **5/14** |
| p15@0.75R T96 | 60.9% | +67.2% | +77.8% | −5.1% | 31.2% | 3/14 | +107.4% | +145.9% | −14.6% | 46.6% | 3/14 |
| p10@1.0R T120 | 53.8% | +52.2% | +75.5% | −12.1% | 32.9% | 2/14 | +81.0% | +133.3% | −26.0% | 48.8% | 3/14 |
| s2.5 p10@0.75R T96 | 60.8% | +59.8% | +65.4% | **−3.7%** | **26.8%** | 2/14 | +98.2% | +116.8% | −9.5% | 41.6% | 2/14 |
| s2.5 p10@1.0R T120 | 54.1% | +51.9% | +60.9% | **+2.7%** | **26.6%** | 1/14 | +79.0% | +104.8% | **−2.4%** | **41.6%** | 2/14 |
| s2.75 p10@0.75R T120 | 60.6% | +52.6% | +54.1% | −4.0% | 29.7% | 1/14 | +85.7% | +93.7% | −11.6% | 44.7% | 1/14 |

The baseline is materially more profitable over broad history: it wins 11/14
half-years against the best ≥50% WR candidate (p10@0.75R T96) at 1.5% risk and
9/14 at 2.5% risk. The candidate's edge is consistency/tail: it has fewer
negative halves and lower max half-year drawdown, but gives up roughly 20% of
average half-year return and ~33–38% of median half-year return. `p10@0.75R
T96` is the best ≥50% WR compromise on median/mean return; p10@0.5R T120 is
rejected on tail risk. Full per-half returns and drawdowns are in
`wr50_halves_all.log` / `wr50_halves_all.json`.

### 11.2 Slow-trade early exit + volume confirmation — a candidate that raises both WR and profit (2026-12-18)

**Question.** The §11 partial-exit family raised WR but lowered avg R, rolling
median and worst-case rolling return. This round looked for levers that raise
**both** win rate and profitability on the broad 2020–2026 history (`data_ext`,
14 calendar halves, OOS = 2025+, both 1.5% and 2.5% risk profiles).

**Method / scripts.** All results use the exact baseline simulator parity
(`research_exit.py`), the 2020–2026 `data_ext` cache (`research_entry_cache.pkl`),
and 0.06%/side fees (stress x2 = 0.12%/side).

* `research_entry.py` / `research_entry_val.py`: 284 single entry-quality
  filters. None beat baseline on rolling/half portfolio return when applied
  alone (e.g. `hour not 0-6` May +269% vs +266% legacy, OOS avgR 0.385 vs 0.386).
* `research_exit.py`: 115 BE/profit-lock/ATR trail/timeout-extension variants
  (sweep results in `research_exit.json`). All raised WR at the cost of sum R /
  OOS avgR; only cutting **slow trades early** raised both.
* `research_fail.py`: 120 failed-breakout "close back inside range" exits — none
  beat baseline on both WR and sumR; rejected.
* `research_replace.py`: same-symbol signal-driven replacement — only +3 to
  +8 R on full history, never fired when combined with early exit; not pursued.
* `research_early.py`: 285 early-exit variants (`MFE<X R` after N bars, current
  R filters, timeouts). `research_early_val2.py` re-validates finalists with a
  **corrected portfolio event order** (see caveat below) across both risks, x2
  fees, 14 halves, 73 rolling 6-month windows and OOS.
* `research_combo.py` / `research_combo_val.py`: entry filters x early exit
  (84 combinations). `research_rvol_sweep.py`, `research_finalist_sweep.py`,
  `research_portfolio_lens.py`, `research_walkforward.py`: threshold, timing,
  slot/compounding and IS→OOS sensitivity checks.

**Portfolio measurement caveat (important).** `backtest.portfolio` sorts events
by `(timestamp, kind)` with exits (kind 0) before entries (kind 1). When a trade
both enters and hits its stop on the same bar (60 trades over 2020–2026, all SL,
−62.8 R total), the exit is processed before its entry and dropped; later exits
can also pop the wrong open position (42 mismatches on the full sample). All
§11.2 portfolio numbers use corrected ordering (`portfolio_fixed` in
`research_early_val2.py`: entry before its same-bar exit). On the corrected
baseline the legacy May–Dec 2026 figures are **+221.1% / DD 25.6% at 1.5%** and
**+437.2% / DD 39.3% at 2.5%** (vs +266.1% / +560.8% in §11 with the old order).
The candidate below is compared against the corrected baseline throughout.

**The two rules.**

1. **Volume confirmation entry filter:** skip breakout signals whose signal bar
   relative volume is `< 1.2×` its 20-bar mean. This already exists in
   `features.apply_filters` as `vol_mult` (production default `0.0`).
2. **Slow-trade early exit:** if a trade has not reached **MFE +1.5 R within 36
   bars (3 days)** after entry, close it at that bar's close. Mechanically it
   cuts failed breakouts before the full −1R stop; costs the occasional slow
   trade that later runs (TIME exits average +2.43 R).

**Trade-level validation (2020–2026, `data_ext`, 0.06% fees).**

| Variant | n | WR | avgR | PF | sumR | OOS n | OOS WR | OOS avgR | OOS sumR | x2-fee WR / avgR | 2021–26 sumR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 3094 | 28.4% | +0.353 | 1.38 | +1091 | 876 | 31.2% | +0.386 | +338 | 28.3% / +0.311 | +913 |
| Early exit only `MFE<1.5R@36b` | 3241 | 31.0% | +0.352 | 1.42 | +1141 | 867 | 31.5% | +0.356 | +325 | 30.3% / +0.314 | +941 |
| Early exit only `MFE<2.0R@36b` | 3357 | 33.2% | +0.345 | 1.45 | +1157 | 944 | 33.1% | +0.350 | +330 | 32.8% / +0.303 | +965 |
| **`rvol>=1.2` + `MFE<1.5R@36b`** | **2806** | **31.9%** | **+0.406** | **1.52** | **+1138** | 786 | 32.7% | +0.399 | +314 | 31.5% / +0.364 | **+945** |
| `rvol>=1.2` + `MFE<2.0R@36b` | 2896 | 33.7% | +0.388 | 1.52 | +1124 | 808 | 34.4% | +0.401 | +324 | 33.3% / +0.347 | +940 |

The primary finalist (`rvol>=1.2` + `MFE<1.5R@36b`) cuts 288 trades (−9%), raises
WR +3.5 pp, avgR +0.053 (+15%), PF 1.38→1.52, total R +47 (+4.3%) and x2-fee
avgR +0.053; OOS WR +1.5 pp and OOS avgR +0.013, though OOS total R is 24 lower
(−7%) because there are 90 fewer OOS trades. WR is higher in all 7 calendar
years (2020–2026), 7/8 pairs higher (DOGE equal), 13/14 halves higher, and
per-year sumR is higher in 6/7 years (2026 lower; higher overall). The early-exit rule fires
347 times (12% of trades): 57.6% WR, avgR +0.112, sumR +39.

`MFE<1.5R@36b` without the volume filter is close: its OOS avgR is below
baseline (+0.356 vs +0.386) and OOS sumR is 325. The volume filter is what
lifts per-trade and OOS quality (avgR +0.406, OOS +0.399) while keeping total R.

**Portfolio validation (corrected order, fixed $1,000, max 3 positions).**

| Metric | Baseline | `rvol>=1.2` + `MFE<1.5R@36b` | `rvol>=1.2` + `MFE<2.0R@36b` |
|---|---:|---:|---:|
| May–Dec 2026, 1.5% (DD, WR) | +221.1% (25.6%, 34.1%) | **+307.3% (22.5%, 43.5%)** | +284.9% (21.3%, 43.2%) |
| May–Dec 2026, 2.5% (DD) | +437.2% (39.3%) | **+719.9% (34.9%)** | +655.6% (33.3%) |
| Rolling-6M median / worst, 1.5% | +57% / −11% | **+67% / −9%** | +65% / −20% |
| Rolling-6M ≥+50%, 1.5% | 40/73 | **45/73** | 43/73 |
| Half-years median / worst, 1.5% | +90% / −11% (1 neg) | **+91% / +8% (0 neg)** | +93% / +6% (0 neg) |
| Half-years geo-mean, 1.5% (all / ex-2021H1) | +82.8% / +74.3% | **+94.5% / +79.8%** | +88.2% / +78.0% |
| Halves beating baseline (1.5% / 2.5%) | — | 8/14 / 8/14 | 9/14 / 9/14 |
| Halves WR beating baseline (1.5% / 2.5%) | — | **13/14 / 13/14** | 13/14 / 13/14 |
| Avg half diff vs baseline (1.5% / 2.5%) | — | +17.5% / +54.7% | +4.7% / +13.9% |
| Rolling-6M median / worst, 2.5% | +81% / −25% | **+105% / −21%** | +101% / −35% |
| Rolling-6M ≥+50%, 2.5% | 51/73 | **52/73** | 56/73 |
| Half-years median / worst, 2.5% | +145% / −25% (1 neg) | **+156% / +4% (0 neg)** | +155% / +1% (0 neg) |
| Fee x2 May–Dec 2026, 1.5% | +186% | **+265%** | +243% |

Slot behaviour explains a difference between trade-level and account results in
May–Dec 2026: the candidate has fewer signals (131 vs 138 closed under 3 slots,
112 vs 130 skipped) and its realized 3-slot sumR is **+111.7 vs baseline +98.2**;
with unlimited slots the window's return is +385.9% vs baseline +401.2%, i.e.
the raw trade set is roughly equal and the gain with 3 slots comes from better
slot allocation (marginal low-volume signals no longer displace better ones).
The candidate's geometric mean of half-year returns is higher both with and
without 2021 H1 (the half with the largest relative gain, +440% vs +240%).

**Robustness / sensitivity.**

* Early-exit threshold: `MFE<1.25R` at 36b is weaker (WR 30.6%, avgR +0.384);
  `1.5R` and `1.75R` are the plateau, `2.0R` raises WR further with lower avgR.
* Timing: 30b is weaker (avgR +0.376); 33b/36b/39b are similar (WR 31–32%,
  sumR 1118–1138); 45b drops WR to 30.3%.
* Volume threshold: 1.1–1.3 all lift WR and total R; 1.2 is the best full-sample
  sumR with OOS avgR at/above baseline. 1.4+ loses too many trades (sumR < base).
* Walk-forward check (`research_walkforward.py`): ranking cells by **IS
  (2020–2024) sumR** puts `MFE<2.0R@36b` first (827) and `rvol>=1.2` +
  `MFE<1.5R@36b` second (824); ranking by IS WR puts `rvol>=1.2` +
  `MFE<2.0R@36b` first. The parameter choice is on the IS profit/WR plateau, and
  OOS avgR is higher than baseline for both. Excluding 2020 entirely (2021–2026)
  the primary finalist still has n=2458, WR 32.2%, avgR +0.384, PF 1.52,
  sumR +945 vs baseline n=2718, 28.6%, +0.336, PF 1.39, +913.

**Honest limitations.**

* It does **not** reach 50% WR; it is ~32% trade WR / ~43% May–Dec portfolio WR.
  If ≥50% WR is mandatory, §11.1 `p10@0.75R T96` remains the compromise.
* OOS total R is 7% lower (fewer, better trades); the OOS edge is per-trade
  (WR, avgR), not aggregate R. Several individual half-years are lower than
  baseline (e.g. 2020 H2, 2023 H1); the half-return average is lifted by 2021 H1.
* The worst rolling 6-month window is still negative (−9% at 1.5%, −21% at 2.5%)
  and rolling drawdowns remain large; this is still a low-WR breakout system.
* The volume filter is already supported (`vol_mult`); the early-exit rule is
  research-only and is **not** implemented in `trader.py` /
  `bot_work/engine.py` yet. Implementing it requires tracking MFE in R and
  bars-held in `manage_paper`/`manage_live` (and mirroring in the engine for
  backtest parity). No active paper setting was changed.

**Recommendation.** If profitability is primary with WR also higher,
`rvol>=1.2` + **early-exit slow trades (`MFE<1.5R` at 36 bars)** is the best
validated candidate so far: higher WR and avgR/PF, higher full-sample and
2021–2026 total R, higher geometric/median half returns, lower May–Dec drawdown,
higher worst rolling window at both risks, and fee-stress robust. Choose
`MFE<2.0R@36b` instead only if maximizing WR (33.7%) is preferred over avgR and
worst-window stability. Both 1.5% and 2.5% profiles would use the same rules;
deployment waits for user approval.
