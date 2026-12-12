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

### 10.10 Current deployment

* `settings.json` — deployed **target** profile: 2h breakout, **1.5% risk**,
  **10R target**, no partial, no trailing, 84-bar (7d) time stop, **20% drawdown
  latch disabled** (`drawdown_pause: false`), paper mode.
* `settings_target25.json` — same strategy at **2.5% risk**, running as a second
  paper bot (`state_target25.json`, `trader_target25.log`) for head-to-head
  comparison.
* `settings_safe.json` — same signals at 1% risk with the 20% latch enabled.
* `settings_balanced.json` — same signals with a 1R partial and break-even;
  lower return, much lower drawdown.
* `settings_live.json` / `settings_testnet.json` — 0.5% risk, 10R, latch on,
  `trading_enabled: false`; enable only with keys and explicit opt-in.
* `settings_intraday.json` — the earlier 1h order-block config, kept for
  comparison.

Research scripts added: `calendar_halves.py`, `risk_25.py`, `risk_25_wr.py`,
`winrate_research.py`, `exit_compare.py`, `tf_hold_focus.py`,
`rolling_windows.py`, `portfolio_tuning.py`, `adaptive_risk.py`,
`filter_grid.py`, `final_report.py`, `final_target.py`.
