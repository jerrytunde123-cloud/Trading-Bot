# Trading-Bot

An automated crypto perpetual-futures trading bot for **Bybit** (USDT linear
perps), with a fully backtested 2h breakout strategy, paper/testnet/live modes,
risk management, and Telegram signal alerts.

> **This is educational software, not financial advice.** Trend-following
> systems win only ~27–30% of trades by design; profits come from a few large
> runners. The deployed profile has historically had 25–40% drawdowns. Never
> trade money you cannot afford to lose.

## Strategy (deployed profile)

* **Bias (4h):** long only while EMA20 > EMA50 and price > EMA50; short on the mirror.
* **Entry (2h):** a closed 2h candle breaks the prior 10-bar high/low in the bias direction.
* **Entry filters:** breakout close at least 1.0×ATR beyond the 4h trend EMA;
  no Monday/Sunday UTC entries; signal-bar relative volume ≥ 1.2× its 20-bar mean.
* **Exit:** 2×ATR stop, 10R target, no trailing, 84-bar (7-day) time stop, plus a
  slow-trade early exit — if the trade has not reached +1.5R MFE within 36 bars
  (3 days), close it at that bar's close.
* **Risk:** 1.5% of equity per trade, max 3 concurrent positions, 3× leverage cap,
  3% daily-loss pause. A separate 2.5% profile is included for comparison.

Signals are computed only on **closed** candles and acted on at the next bar's
open (verified by `alpha/test_parity.py`).

## Layout

```
exchange.py          # Bybit V5 REST client + paper broker (Binance kline fallback)
requirements.txt
bot_work/
  engine.py          # execution/backtest engine (intrabar stop/target/early exit)
  analyze.py         # resampling helper used by features/backtest
alpha/
  trader.py          # paper / testnet / live trader (--loop, --once, --status)
  features.py        # causal features, triggers, filters, HTF bias
  backtest.py        # split, metrics, portfolio simulator
  test_*.py          # feature / parity / trader tests
  research*.py       # backtests and edge studies
  research*.json     # saved research results (finalist validation, sweeps)
  settings*.json     # strategy/risk profiles (secrets blanked)
  README.md          # detailed strategy, results and usage
  research_report.md # full results, feasibility math, caveats
  fng.csv            # cached Fear & Greed history
```

`alpha/trader.py` adds the repo root to `sys.path`, so `exchange.py` must stay
one level above `alpha/`. Backtests and the tests that load local history need
the 15m CSVs under `bot_work/data/` (not committed — see `.gitignore`). The
paper trader fetches candles from Bybit with an automatic Binance public
fallback, so `bot_work/data/` is optional for live/paper operation.

## Quick start (paper — no keys needed)

```bash
pip install -r requirements.txt
cd alpha

# verify the install
python test_features.py
python test_parity.py
python test_trader.py

# run the default 1.5% profile
python trader.py --status
python trader.py --loop          # or: setsid nohup ./run_alpha.sh settings.json &
```

## Going live

Live trading is **off by default** and requires all of:

1. `"paper": false`
2. `"trading_enabled": true`
3. `api_key` + `api_secret` in the settings file, or `BYBIT_API_KEY` /
   `BYBIT_API_SECRET` in the environment.

Use a Bybit **subaccount** in **one-way** position mode with an API key that has
**Contract Trading** permission only (withdrawals disabled). **Test on testnet
first** with `settings_testnet.json` (0.5% risk, drawdown latch on).

## Telegram alerts

Set `telegram_token` and `telegram_chat_id` in your settings file to receive:

* `📡 SIGNAL` — a new setup (entry, SL, TP, R:R), even if not taken;
* `✅ FILLED` — an executed trade;
* partial/close and drawdown-pause notices.

Secrets are **not** committed — the settings files in this repo ship blank.

## Configuration

All profiles live in `alpha/`:

| File | Risk | Notes |
|---|---|---|
| `settings.json` | 1.5% | deployed target, 10R, volume filter + early exit, no latch |
| `settings_target25.json` | 2.5% | same rules at higher risk/drawdown |
| `settings_safe.json` | 1.0% | 20% drawdown latch on |
| `settings_balanced.json` | 1.0% | 1R partial + break-even |
| `settings_testnet.json` / `settings_live.json` | 0.5% | live templates, latch on, disabled |

See `alpha/README.md` and `alpha/research_report.md` for results and caveats.
