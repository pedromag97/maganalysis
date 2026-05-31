"""MAGANALYSIS Telegram bot — catalyst alerts."""
import os
import logging
from datetime import time, date
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

import catalysts
from catalysts import Catalyst, VALID_KINDS
from scheduler import check_and_send

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("maganalysis")

TZ = ZoneInfo("Europe/Lisbon")
DB_PATH = "maganalysis.db"


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "MAGANALYSIS online.\n\n"
        "/catalyst ADD <TICKER> <YYYY-MM-DD> <kind> <label...>\n"
        "/catalyst LIST\n"
        "/catalyst DEL <id>\n\n"
        f"kinds: {', '.join(sorted(VALID_KINDS))}"
    )


async def cmd_catalyst(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = context.bot_data["conn"]
    chat_id = update.effective_chat.id
    args = context.args

    if not args:
        await update.message.reply_text("Usage: /catalyst ADD|LIST|DEL ...")
        return

    sub = args[0].upper()

    if sub == "LIST":
        rows = catalysts.list_catalysts(conn, chat_id)
        if not rows:
            await update.message.reply_text("No catalysts tracked.")
            return
        lines = []
        today = date.today()
        for cid, ticker, label, ev_date_str, kind in rows:
            ev = date.fromisoformat(ev_date_str)
            days = (ev - today).days
            tag = f"{days}d" if days >= 0 else "past"
            lines.append(f"`{cid}` {ticker} — {ev_date_str} ({tag}) — {kind}\n   {label}")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    elif sub == "DEL":
        if len(args) < 2 or not args[1].isdigit():
            await update.message.reply_text("Usage: /catalyst DEL <id>")
            return
        ok = catalysts.delete_catalyst(conn, int(args[1]), chat_id)
        await update.message.reply_text("Deleted." if ok else "Not found.")

    elif sub == "ADD":
        # /catalyst ADD HIMS 2026-08-10 earnings Q2 earnings - decisive GLP-1 test
        if len(args) < 5:
            await update.message.reply_text(
                "Usage: /catalyst ADD <TICKER> <YYYY-MM-DD> <kind> <label...>"
            )
            return
        ticker, date_str, kind = args[1], args[2], args[3].lower()
        label = " ".join(args[4:])
        if kind not in VALID_KINDS:
            await update.message.reply_text(
                f"Invalid kind. Use: {', '.join(sorted(VALID_KINDS))}"
            )
            return
        try:
            ev_date = date.fromisoformat(date_str)
        except ValueError:
            await update.message.reply_text("Date must be YYYY-MM-DD.")
            return
        cid = catalysts.add_catalyst(
            conn, Catalyst(ticker, label, ev_date, kind), chat_id
        )
        await update.message.reply_text(f"Added catalyst `{cid}`: {ticker} {date_str}",
                                        parse_mode="Markdown")
    else:
        await update.message.reply_text("Unknown subcommand. Use ADD, LIST or DEL.")


async def daily_catalyst_check(context: ContextTypes.DEFAULT_TYPE):
    conn = context.bot_data["conn"]

    def send(chat_id, text):
        context.application.create_task(
            context.bot.send_message(chat_id, text, parse_mode="Markdown")
        )

    n = check_and_send(conn, send)
    log.info("Daily catalyst check: %d alert(s) sent", n)


def main():
    token = os.environ["TELEGRAM_BOT_TOKEN"]

    conn = catalysts.get_conn(DB_PATH)
    catalysts.init_db(conn)

    app = Application.builder().token(token).build()
    app.bot_data["conn"] = conn

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("catalyst", cmd_catalyst))

    app.job_queue.run_daily(
        daily_catalyst_check, time=time(hour=8, minute=0, tzinfo=TZ)
    )

    log.info("MAGANALYSIS starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
