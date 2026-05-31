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
| `/catalyst ADD <TICKER> <YYYY-MM-DD> <kind> <label...>` | Add a catalyst |
| `/catalyst LIST` | List tracked catalysts with days remaining |
| `/catalyst DEL <id>` | Remove a catalyst |

`kind` is one of: `earnings`, `regulatory`, `deadline`.

### Warning windows (days before event)

| Kind | Alerts at |
|---|---|
| earnings | 7, 3, 1, 0 |
| regulatory / deadline | 30, 14, 7, 3, 1, 0 |

Each alert fires once. The daily check runs at 08:00 `Europe/Lisbon`.

## Example

```
/catalyst ADD HIMS 2026-08-10 earnings Q2 earnings - decisive GLP-1 thesis test
/catalyst ADD OKLO 2026-07-04 deadline DOE reactor deadline
/catalyst ADD EOSE 2026-07-29 earnings Q2 earnings
```

## Notes

- Earnings dates often get rescheduled by companies — verify and update manually.
- Token and DB are gitignored. Never commit `.env` or `*.db`.
