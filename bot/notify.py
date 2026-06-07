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


def _load_dotenv():
    """Minimal .env loader (no dependency): populate os.environ from ../.env if present.
    Existing env vars take precedence (we don't overwrite a value already set)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln or ln.startswith("#") or "=" not in ln:
                    continue
                k, v = ln.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except Exception:
        pass


_load_dotenv()


def send(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(f"[telegram:disabled] {text}", flush=True)
        return False
    try:
        # Plain text (no parse_mode): robust against underscores/special chars in
        # dynamic content like "trend_pullback" that break Telegram Markdown (HTTP 400).
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text.replace("*", "")},
            timeout=10,
        )
        if r.status_code != 200:
            print(f"[telegram:error {r.status_code}] {text}", flush=True)
            return False
        return True
    except Exception as e:  # never let a notification failure break trading
        print(f"[telegram:exception {type(e).__name__}] {text}", flush=True)
        return False
