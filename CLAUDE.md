# MAGANALYSIS — Project Context

Telegram bot for tracking dated market catalysts (earnings, regulatory events,
deadlines) with scheduled warning alerts. Part of the broader "MAGANÁLISE do
Mercado" investment system (DD / BUY / WATCHLIST / PORTFOLIO / SELL commands and
decision frameworks).

## Stack

- Python 3.11+
- `python-telegram-bot[job-queue]` >= 20.0 (async, JobQueue for scheduling)
- `yfinance` >= 0.2.40 (earnings date auto-fetch)
- SQLite (stdlib `sqlite3`) — single local DB file, no server

## Files

| File | Responsibility |
|---|---|
| `bot.py` | Entry point. Command handlers (`/start`, `/catalyst`), JobQueue wiring, DB init. |
| `catalysts.py` | Data model (`Catalyst` dataclass) + all SQLite CRUD. |
| `scheduler.py` | Daily check logic: which alerts are due, dispatch, idempotency. |
| `earnings.py` | yfinance fetch with two-method fallback + date-type coercion. |

## Data model

Two SQLite tables:
- `catalysts` — id, ticker, label, event_date (nullable), kind, chat_id, estimated.
  UNIQUE(ticker, kind, chat_id). Nullable date = pending auto-fetch (earnings only).
- `catalyst_alerts_sent` — (catalyst_id, days_before, sent_at). Tracks which warning
  windows already fired, for idempotency. FK cascade-deletes with the catalyst.

## Behaviour

**Kinds & warning windows** (days before event that trigger an alert):
- `earnings` → 7, 3, 1, 0
- `regulatory` / `deadline` → 30, 14, 7, 3, 1, 0 (actionable earlier in advance)

**Auto-fetch (earnings only):** add without a date, then `/catalyst SYNC` pulls the
next earnings date from Yahoo via yfinance. Fetched dates are flagged `estimated`
(Yahoo gives analyst estimates, not confirmed dates). Deadlines/regulatory have no
data source — always manual, date required at ADD time.

**Date-change handling:** when SYNC detects a moved earnings date, `update_date()`
wipes that catalyst's `catalyst_alerts_sent` rows so the new date alerts fresh.
Without this, alerts already "sent" for the old date would block the new ones.

**Idempotency:** each (catalyst, days_before) window fires exactly once. Re-running
the daily check the same day sends nothing new.

**Scheduling:** daily check at 08:00 `Europe/Lisbon` (tz explicit — avoid UTC drift).
SYNC is manual-only by user choice.

## Commands

```
/catalyst ADD <TICKER> <kind> <label...> [YYYY-MM-DD]
/catalyst LIST
/catalyst SYNC
/catalyst DEL <id>
```

Date is optional for earnings (auto-fetch), required for deadline/regulatory.

## Conventions

- Code, comments, and bot-facing messages all in English.
- Token from `TELEGRAM_BOT_TOKEN` env var — never hardcoded, never committed.
- `.env` and `*.db` are gitignored. `.env.example` documents required vars.
- Markdown parse mode for Telegram messages.

## Known limitations / next steps

- **yfinance fragility:** scrapes unofficial Yahoo endpoints; breaks when Yahoo
  changes its site. If SYNC returns "No data" for everything, update yfinance.
  Manual date entry is always the fallback.
- **Network egress:** SYNC needs Yahoo Finance reachable. In Cowork/Code, confirm
  Yahoo is allowed in network egress settings — local execution alone isn't enough.
- **Not yet done:** scheduled/automatic SYNC (currently manual); integration with
  portfolio & watchlist (cross-reference catalyst ticker with held positions /
  stop-losses); bringing DD/BUY/WATCHLIST analysis commands into the bot itself.

## Testing notes

Core logic is testable without a live network by mocking `fetch_next_earnings`.
The pending→sync→alert→reschedule flow and `_coerce_date` (handles date / datetime /
pandas Timestamp) have been verified. The live yfinance fetch itself needs a real
network and should be tested with a real ticker once running locally.
