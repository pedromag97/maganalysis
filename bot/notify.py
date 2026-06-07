"""Telegram notifier. Sends alerts to you; never blocks or stops trading.

Config via env vars (same token style as the maganalysis bot):
  TELEGRAM_BOT_TOKEN  - your bot token
  TELEGRAM_CHAT_ID    - your chat id (where alerts are sent)

If either is missing, alerts are just printed to the console (no crash), so the bot
runs fine without Telegram configured.
"""
from __future__ import annotations

import os

import requests


def send(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(f"[telegram:disabled] {text}", flush=True)
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=10,
        )
        if r.status_code != 200:
            print(f"[telegram:error {r.status_code}] {text}", flush=True)
            return False
        return True
    except Exception as e:  # never let a notification failure break trading
        print(f"[telegram:exception {type(e).__name__}] {text}", flush=True)
        return False
