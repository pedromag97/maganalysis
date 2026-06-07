"""One-shot Telegram setup helper.

Usage:
  1) Create a bot with @BotFather on Telegram -> get the TOKEN.
  2) Send ANY message to your new bot (e.g. "hi") from your account.
  3) Run:  python setup_telegram.py <TOKEN>
     It finds your chat id from getUpdates, writes ../.env (gitignored), and sends
     a test message to confirm.

Re-run any time; it overwrites the two TELEGRAM_* lines in .env only.
"""
import os
import sys

import requests

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")


def find_chat_id(token: str):
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise SystemExit(f"Telegram API error: {data}")
    chats = {}
    for upd in data.get("result", []):
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat = msg.get("chat")
        if chat:
            chats[chat["id"]] = chat.get("username") or chat.get("first_name") or chat.get("title")
    return chats


def write_env(token: str, chat_id):
    lines = []
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines()
                     if not ln.startswith(("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"))]
    lines.append(f"TELEGRAM_BOT_TOKEN={token}")
    lines.append(f"TELEGRAM_CHAT_ID={chat_id}")
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote token + chat id to {os.path.abspath(ENV_PATH)} (gitignored).")


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python setup_telegram.py <BOT_TOKEN>")
    token = sys.argv[1].strip()
    chats = find_chat_id(token)
    if not chats:
        raise SystemExit("No chats found. Send a message to your bot first, then re-run.")
    chat_id = sys.argv[2] if len(sys.argv) > 2 else list(chats.keys())[0]
    print("Chats that have messaged this bot:")
    for cid, name in chats.items():
        print(f"  {cid}  ({name})")
    print(f"Using chat id: {chat_id}")
    write_env(token, chat_id)
    # send a test message
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat_id, "text": "✅ QQQ/FTMO bot connected. Heartbeats will arrive here."},
                      timeout=15)
    print("Test message sent." if r.status_code == 200 else f"Test failed: {r.text}")


if __name__ == "__main__":
    main()
