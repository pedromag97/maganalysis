# MAGANALYSIS

Telegram bot for tracking dated market catalysts (earnings, regulatory events, deadlines)
with scheduled warning alerts.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in TELEGRAM_BOT_TOKEN
```

Get a token from [@BotFather](https://t.me/BotFather).

## Run

```bash
export $(cat .env | xargs)   # or use a dotenv loader
python bot.py
```

## Commands

| Command | Description |
|---|---|
| `/catalyst ADD <TICKER> <kind> <label...> [YYYY-MM-DD]` | Add a catalyst. Date is optional for `earnings` (auto-fetched via SYNC), required for `deadline`/`regulatory`. |
| `/catalyst LIST` | List tracked catalysts with days remaining; shows `pending sync` and `est.` flags |
| `/catalyst SYNC` | Fetch/update earnings dates from Yahoo for all earnings catalysts |
| `/catalyst DEL <id>` | Remove a catalyst |

`kind` is one of: `earnings`, `regulatory`, `deadline`.

### Auto-fetch (earnings only)

Add an earnings catalyst without a date, then sync:

```
/catalyst ADD HIMS earnings Q2 - decisive GLP-1 thesis test
/catalyst SYNC
```

`SYNC` pulls the next earnings date from Yahoo (via yfinance) for every earnings
catalyst, updates any that changed, and wipes stale alert history so the new date
alerts fresh. Fetched dates are marked **estimated** (`est.`) — Yahoo dates are
often analyst estimates, not the company's confirmed date. Deadlines and
regulatory events have no data source and are always manual.

### Warning windows (days before event)

| Kind | Alerts at |
|---|---|
| earnings | 7, 3, 1, 0 |
| regulatory / deadline | 30, 14, 7, 3, 1, 0 |

Each alert fires once. The daily check runs at 08:00 `Europe/Lisbon`.

## Example

```
/catalyst ADD HIMS earnings Q2 - decisive GLP-1 thesis test
/catalyst ADD ONDS earnings Q2 earnings
/catalyst ADD OKLO deadline DOE reactor deadline 2026-07-04
/catalyst SYNC
```

## Notes

- Earnings dates often get rescheduled by companies — verify and update manually.
- Token and DB are gitignored. Never commit `.env` or `*.db`.
