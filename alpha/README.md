# Alpha — intraday multi-factor crypto bot

A from-scratch intraday bot built on top of the validated backtest engine in
`../bot_work/engine.py`. It combines several independent signal families and a
higher-timeframe direction filter, then trades the best combination found by
out-of-sample research.

This is **not** the older `bybit_bot.py` S/R strategy. It is a separate project
with its own settings, state and trader.

## Strategy

**2h breakout, filtered by a 4h EMA(20/50) cross, 7-day max hold.**

* **Direction (4h):** long only while 4h EMA20 > EMA50 and price is above
  EMA50; short only on the mirror. Higher timeframe is used only for bias.
* **Entry (2h):** a closed 2h candle breaks the prior 10-bar high (long) or low
  (short) in the direction of the 4h bias.
* **Entry filter:** the breakout close must be at least **1.0×ATR away from the
  4h trend EMA** (`ema_dist_min: 1.0`), so it only takes meaningful extensions,
  not breakouts that are already hugging the mean; **no entries on Monday or
  Sunday UTC** (`skip_dow: [0, 6]`); and the signal bar's relative volume must
  be at least **1.2× its 20-bar mean** (`vol_mult: 1.2`) to confirm real
  participation. The filters raise win rate *and* average R out of sample
  (see §10.11 and §11.2).
* **Exit:** 2×ATR stop, a **10R target** (still lets a winner run, but takes the
  occasional big trend instead of only relying on the 7-day time stop),
  **no trailing stop**, an 84-bar (7-day) time stop, and a **slow-trade early
  exit**: if the trade has not reached **+1.5R MFE within 36 bars (3 days)**,
  close it at that bar's close (`early_exit_bars: 36`,
  `early_exit_if_mfe_below: 1.5`). The deployed profiles take no partial;
  `settings_balanced.json` takes a partial and moves the stop to break-even.
* **Risk:** the deployed target profile risks **1.5% of equity per trade**, max
  3 concurrent positions, max 3× leverage, 3% daily loss pause, and the 20%
  max-drawdown latch is **disabled** (`drawdown_pause: false`) to let the
  account recover. `settings_target25.json` is the same strategy at **2.5%**
  risk for a higher-return / higher-drawdown paper comparison.
  `settings_safe.json` uses 1% risk with the latch enabled;
  `settings_balanced.json` adds a 1R partial and break-even.

Signals are computed only on **closed** candles. The bot acts at the open of the
next 2h candle, matching `engine.simulate` (verified by `test_parity.py`).

The deployed target profile (**10R target + EMA-distance, weekday and volume
filters + slow-trade early exit**, 2020–2026 history) has trade WR **31.9%**,
avgR **+0.406**, PF 1.52 and total R **+1138** versus baseline 28.4% / +0.353 /
1.38 / +1091 (`data_ext`, 0.06%/side fees; OOS 2025–2026: WR 32.7%, avgR
+0.399). On the May–Dec 2026 window (3 slots, corrected portfolio event order)
$1,000 becomes **$4,073 (+307%)** with **22.5% max drawdown** at 1.5% risk;
`settings_target25.json` (2.5% risk) reaches **$8,199 (+720%)** with 34.9%
drawdown. Across 73 rolling 6-month windows the median is **+67%** at 1.5%
(+105% at 2.5%), worst −9% / −21%, and 45/73 (52/73) clear +50%. On **14
disjoint calendar half-years (2020 H1 → 2026 H2)** the median is **+91%**
(+156% at 2.5%), worst **+8%** (+4%), no negative halves, and WR is higher than
baseline in 13/14 halves. The older +266% / +561% May–Dec figures used a
portfolio ordering that dropped same-bar stop-outs; see `research_report.md`
§11.2 for the corrected comparison. Read §10–§11.2 before treating the target
as reliable.

**Deployment note (2026-12-18):** the early-exit rule is implemented in
`trader.py` (paper and live) and `../bot_work/engine.py` / `backtest.py`
(backtest parity), and both `settings.json` (1.5%) and
`settings_target25.json` (2.5%) carry the new parameters. The alternative
profiles (`settings_safe.json`, `settings_balanced.json`, `settings_testnet.json`,
`settings_live.json`) keep their older exit rules (no volume filter or early
exit), and `settings_live.json` ships with `trading_enabled: false`.

## Signal families available

`features.py` implements, all causal and no-lookahead:

| Family | Function | Notes |
|---|---|---|
| Horizontal S/R | `sr_touch_signals` | clustered pivots, ATR tolerance |
| Trendlines | `trendline_signals` | confirmed pivots, touch + rejection |
| Order blocks | `order_block_triggers` | displacement + mitigation |
| Fair value gaps | `fvg_triggers` | 3-bar imbalance mitigation |
| Liquidity sweeps | `sweep_triggers` | stop-hunt reversal, volume aware |
| Trend pullback | `pullback_triggers` | EMA pullback in LTF trend |
| Breakout | `breakout_triggers` | N-bar range break |
| Volume | `rvol` | relative volume vs 20-bar mean |
| Sentiment | `fng_aligned` | Alternative.me Fear & Greed, daily |
| Regime | `htf_bias` | 4h EMA trend/cross/slope |

Only the combinations that survived out-of-sample testing are enabled by
default. The others are available for further research.

## Files

| File | Purpose |
|---|---|
| `features.py` | features, triggers, filters, strategy composition |
| `backtest.py` | train/test split, pooled metrics, portfolio simulator |
| `research.py` | parameterised multi-pair / multi-timeframe evaluation |
| `eval_finalists.py` | the finalist comparison used for the report |
| `sensitivity.py` | parameter-robustness check around the chosen config |
| `test_features.py` | smoke + no-lookahead tests |
| `test_parity.py` | live-vs-backtest signal parity |
| `test_trader.py` | paper trade lifecycle + risk-gate tests |
| `trader.py` | paper / testnet / live trader |
| `settings.json` | deployed target: 1.5% risk, 2h breakout, 10R target, no latch |
| `settings_target25.json` | same strategy at 2.5% risk (higher return/DD, paper) |
| `settings_safe.json` | 1% risk, same signals, 20% drawdown latch enabled |
| `settings_balanced.json` | same signals, 1R partial + break-even, lower DD |
| `settings_testnet.json` | testnet template, 0.5% risk, 10R, trading disabled |
| `settings_live.json` | mainnet template, 0.5% risk, 10R, trading disabled |
| `settings_intraday.json` | earlier 1h order-block config |
| `calendar_halves.py` | disjoint Jan–Jun / Jul–Dec 2021–2026 comparison |
| `risk_25.py` | 2%/2.5%/3% risk vs positions/brake grid |
| `winrate_research.py` | win-rate vs profit study (partials, BE, trails, filters) |
| `risk_25_wr.py` | at 2.5%: can any filter cut DD without losing profit? |
| `exit_compare.py` | corrected exit/trailing comparison |
| `tf_hold_focus.py` | timeframe × hold-duration finalists |
| `rolling_windows.py` | every rolling 6-month window since 2021 |
| `portfolio_tuning.py` | position-count and portfolio construction tests |
| `adaptive_risk.py` | latch vs taper vs cooldown vs no-brake |
| `final_report.py` | clean numbers for the deployed profile |
| `deep_screen.py` / `deep_screen2.py` | ~50-variant filter/exit screens |
| `deep_validate.py` | OOS + per-pair + per-half validation of finalists |
| `deep_final.py` / `deep_robust.py` | chosen-filter deep numbers and robustness |
| `wr50_research.py` / `wr50_grid2.py` | ≥50% WR exit/stop/timeout screens (321 variants) |
| `wr50_final.py` | OOS, rolling-6M, fee-stress and half-year validation of finalists |
| `wr50_profiles.py` | 1.5% vs 2.5% risk backtests for win-rate finalists |
| `wr50_halves_all.py` | all Jan–Jun / Jul–Dec halves 2020–2026 at 1.5% and 2.5% |
| `research_entry.py` / `research_entry_val.py` | entry-quality filter screen + portfolio validation |
| `research_exit.py` | extended exit simulator (baseline parity): early exit, BE, locks, trail, extension |
| `research_early.py` / `research_early_val2.py` | slow-trade early-exit sweep + corrected-order portfolio validation |
| `research_fail.py` / `research_replace.py` | failed-breakout exits and signal-driven replacement screens (rejected) |
| `research_combo.py` / `research_combo_val.py` | entry filters × early exit (84 combos) + validation |
| `research_rvol_sweep.py` / `research_finalist_sweep.py` | volume-threshold, timing and MFE sensitivity of the finalist |
| `research_portfolio_lens.py` / `research_walkforward.py` / `research_finalist_detail.py` | slot/compounding lens, IS→OOS check, finalist breakdown |
| `watchdog.sh` | relaunch watchdog for both paper bots (30s check) |
| `research_report.md` | full results and honest limitations (§11.1 = ≥50% WR study, §11.2 = WR+profit candidate) |

## Usage

```bash
cd ~/alpha

# tests
python test_features.py
python test_parity.py
python test_trader.py

# evaluate the chosen config across pairs and timeframes
python research.py

# paper / testnet / live trader (settings.json = 1.5% / 10R target profile)
python trader.py --once       # one cycle (cron friendly)
python trader.py --loop       # run continuously, wakes after each 2h close
python trader.py --status
python trader.py --resume     # clear a latched drawdown pause

# launch both risk profiles side by side (separate state + log files)
setsid nohup ./run_alpha.sh settings.json >> run_alpha.log 2>&1 < /dev/null &
setsid nohup ./run_alpha.sh settings_target25.json >> run_alpha25.log 2>&1 < /dev/null &

# optional: relaunch watchdog (checks both profiles every 30s)
setsid nohup ./watchdog.sh >> watchdog.log 2>&1 < /dev/null &

# safer / balanced profiles
./run_alpha.sh settings_safe.json       # 1% risk + 20% latch
./run_alpha.sh settings_balanced.json   # 1R partial + break-even
```

`trader.py` is **paper by default**. Live trading requires all of:

1. `"paper": false`
2. `"trading_enabled": true`
3. `api_key` + `api_secret` in `settings.json` (or `BYBIT_API_KEY` /
   `BYBIT_API_SECRET` in the environment)

If any is missing the trader refuses to start. Testnet is selected with
`"testnet": true`.

Put a file named `STOP` in `~/alpha` to block all new entries immediately.

## Going live (testnet first)

Do **not** start on mainnet. Use a Bybit **subaccount**, enable USDT perpetuals,
set the account to **one-way position mode** (the bot uses `positionIdx=0`), and
create an API key with **Contract Trading** permission only — never withdrawal.

1. Create a testnet key at `testnet.bybit.com` and fund the testnet account.
2. Put the key in the environment (do not commit it):
   ```bash
   cd ~/alpha
   export BYBIT_API_KEY='your-testnet-key'
   export BYBIT_API_SECRET='your-testnet-secret'
   ```
3. `settings_testnet.json` is already a safe template: `paper:false`,
   `testnet:true`, 0.5% risk, 20% latch on, 180-minute stale-data guard. Set
   `"trading_enabled": true` only when you are ready.
4. Dry run one cycle, then check status:
   ```bash
   python trader.py --once --settings settings_testnet.json
   python trader.py --status --settings settings_testnet.json
   tail -n 30 trader_testnet.log
   ```
5. Run the loop:
   ```bash
   setsid nohup ./run_alpha.sh settings_testnet.json >> run_alpha.log 2>&1 < /dev/null &
   ```
6. Confirm the Bybit testnet position, size, stop-loss and take-profit match the
   bot. Test for at least a few weeks, including a stop-out and a time-stop.

For mainnet, repeat with `settings_live.json` and mainnet keys, but keep
`risk_pct` at **0.5%** until you have seen real fills and drawdown behaviour.
Raise it slowly toward 1.5% only if you accept the 26–40% drawdowns shown in
`research_report.md` §10. Set `"trading_enabled": true` only after the key is in
place.

Operational notes:

* Stop the paper loop before starting a live loop; only one process should own a
  state file. `ps -ef | grep trader.py`, then `kill <pid>`.
* `touch STOP` blocks new entries immediately; `rm STOP` resumes. Existing
  positions are still managed.
* `python trader.py --resume --settings settings_live.json` clears a latched
  drawdown pause (not needed when `drawdown_pause:false`).
* Termux can kill background processes. Keep the phone charging/networked,
  allow Termux to run in the background, and restart the loop after reboots.
* The stale-data guard refuses live/testnet entries when the newest 2h bar is
  older than `max_data_age_min` (180 minutes in the templates). If you see
  `bybit data ... timed out` in the log, fix the network before trusting it.

## Telegram

`telegram_token` and `telegram_chat_id` are set in every `settings*.json`, so
each profile can message you. Leave them blank to disable.

* **Signal alerts:** the moment a new setup is found, the bot sends
  `📡 SIGNAL <SYMBOL> <SIDE>` with entry, SL, TP and R:R — even if it does not
  take the trade (e.g. max positions open, marked `⚠️ Not taken`). Alerts are
  deduped per bar, so no repeats after a restart.
* **Fill / exit / pause messages:** `✅ FILLED`, partial/close, and
  `🛑 Max drawdown` notices are always sent.
* To avoid duplicate alerts when running two profiles, only the primary
  `settings.json` (1.5%) sends signal alerts: it has `"signal_alerts": true`
  while `settings_target25.json` has `"signal_alerts": false` (it still sends
  its own fill/exit confirmations). Flip the flag to change which bot alerts.

## Data

* Backtests use `../bot_work/data/{SYMBOL}_15m.csv`, resampled to the target
  timeframe.
* The live trader fetches ~1,800 2h candles from Bybit (paginated) so the 4h
  EMA200 is fully warmed. If Bybit is unreachable, it falls back to public
  Binance klines (`data-api.binance.vision` then `api.binance.com`, paginated)
  and only then to the local CSVs. A 5-minute circuit breaker avoids stalling on
  a dead host; the watchdog relaunches either bot if it is killed.
* Fear & Greed history is cached in `fng.csv`.

## Caveats

Read `research_report.md` §10 before risking money. In short: the deployed 2h
breakout is positive every calendar year 2021–2026 in this sample, with test
avgR +0.196 and recent avgR +0.285, but it is a low-win-rate trend system whose
May–Dec 2026 result (+170.4%) relied on a handful of large runners (top 8 trades
= 98% of R). Rolling 6-month median at 1.5% risk is +55.4% with 52% of windows
above +$500, but drawdowns are large (26% median, 40% worst) and the weakest
window was −27.2%. The target profile deliberately disables the 20% drawdown
latch; that is a real risk increase, not a free lunch. Paper-trade first.
