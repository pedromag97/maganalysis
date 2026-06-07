# QQQ / US100 FTMO bot

A Python trading bot for a NASDAQ-100 instrument (QQQ proxy / FTMO `US100` CFD),
running the **same** strategy that was validated in `../backtest/`. Built for an
FTMO-style prop account: it trades actively (FTMO requires trades — you can't just
buy and hold) while respecting the prop-firm risk limits.

## ⚠️ Honest expectations (read this first)

This is a **survival-grade** bot, not a get-rich machine. From the backtests in
`../backtest/FINDINGS.md`:

- Realistic gross return on a $100k account in a **normal, bear-inclusive** regime:
  **~$180–400/month**. The bigger numbers you see on 3-year QQQ data are a *bull-market*
  artifact (beta), not skill — they will shrink or reverse in a flat/down market.
- The edge is small (profit factor ~1.1–1.3, win rate ~38–42% at 1:2 reward:risk).
- It will **not** reliably produce €650/month on one $100k account. See
  `../backtest/paths_to_650.py` for why (that needs ~€111k of own capital, or
  ~$520k of funded allocation).

The bot's job is to extract a small real edge **without breaching FTMO limits** — not
to manufacture a return that the market doesn't offer.

## Strategy

- **Entry (default `trend_pullback`):** long when `close > SMA200` and `RSI(2) < 30`
  (a dip in an uptrend); short when `close < SMA200` and `RSI(2) > 70`. Alternative:
  `momentum` (50/200 SMA trend) — but it breached the FTMO drawdown guard in testing,
  so `trend_pullback` is the default.
- **Exit:** fixed bracket — stop at 1×ATR (= $500 risk by sizing), target at 2×ATR (1:2).
- **Position size:** `risk_usd / stop_distance`, so a stop-out always loses ~$500.
- **Kill-switch (ALERT-ONLY):** the bot tracks its own (shadow-tracked) equity curve and
  sends you a **Telegram alert** when equity drops below its 20-trade moving average — and
  again when it recovers. With hysteresis (±1.5% band) so you get ~2-3 alerts/year, not
  spam. It does **not** pause trading — YOU decide whether to stop the bot. (In a bull
  market, auto-pausing actually hurt returns, so alert-only is the better default; in a
  bear market it means you must act on the alert yourself.)

## Status heartbeat

In live/realtime mode the bot sends a **status message to Telegram every 10 minutes**
(`--heartbeat` seconds, default 600): current equity, overall & daily P&L %, open
position, kill-switch state, and the last signal. So you always know it's alive and
what it's doing — even when there are no trades.

Test the heartbeat locally (3 beats, 2s apart, then exits):
```powershell
..\.venv-bt\Scripts\python.exe live_bot.py --demo-heartbeat 3 --heartbeat 2 --poll 1
```

## FTMO guards (survive first)

- **Daily guard:** stops new trades (and flattens) at −4% on the day — buffer under the
  5% hard daily-loss rule.
- **Overall guard:** halts the bot entirely at −8% from the initial balance — buffer
  under the 10% max-drawdown rule.

## Files

| File | Role |
|---|---|
| `strategy.py` | Pure strategy logic + indicators + `ShadowTracker` kill-switch. Identical to backtest. |
| `broker.py` | `PaperBroker` (simulation) and `MT5Broker` (live FTMO via MetaTrader 5). |
| `live_bot.py` | Main loop: bars → indicators → FTMO guards + kill-switch alert → orders. |
| `notify.py` | Telegram notifier (alerts only; never blocks trading). |

## Setup

```powershell
# from the repo root
python -m venv .venv-bt
.\.venv-bt\Scripts\python.exe -m pip install -r bot\requirements.txt
```

### Telegram alerts (optional but recommended)

The kill-switch and FTMO guards send alerts to your Telegram. Set two env vars:

```powershell
$env:TELEGRAM_BOT_TOKEN = "your-bot-token"   # from @BotFather
$env:TELEGRAM_CHAT_ID   = "your-chat-id"     # your personal chat id
```

Without them the bot still runs — alerts just print to the console (`[telegram:disabled]`).

## Run — paper (zero risk, do this first)

```powershell
cd bot
# replay the cached historical data (live == backtest sanity check):
..\.venv-bt\Scripts\python.exe live_bot.py --replay ..\backtest\QQQ_1h.csv
# or paper-trade against fresh Yahoo data:
..\.venv-bt\Scripts\python.exe live_bot.py --signal trend_pullback
```

## Run — live on FTMO (MetaTrader 5)

1. Install the **FTMO MetaTrader 5** terminal and log into your account.
2. `pip install MetaTrader5` (Windows only).
3. Find the exact NASDAQ-100 symbol in your FTMO Market Watch (e.g. `US100.cash`).
4. Dry check (refuses to send orders without `--live`):
   ```powershell
   ..\.venv-bt\Scripts\python.exe live_bot.py --mode mt5 --symbol US100.cash
   ```
5. Go live (sends real orders — start on a CHALLENGE/demo, never straight to funded):
   ```powershell
   ..\.venv-bt\Scripts\python.exe live_bot.py --mode mt5 --symbol US100.cash --live
   ```

Keep the terminal + this script running on the machine during market hours.

## Tuning knobs (`--` flags / `StrategyConfig`)

`--signal` (trend_pullback|momentum), `--rr` (reward:risk, default 2), `--risk` (USD per
trade, default 500). Drawdown buffers live in `FTMOConfig` in `live_bot.py`.

## Disclaimer

For research/education. Trading leveraged prop accounts can lose the account on a single
rule breach. Do not fund fixed obligations (e.g. a mortgage) from this. Past backtested
performance is not a promise of future results.
