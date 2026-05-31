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
from earnings import fetch_next_earnings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("maganalysis")

TZ = ZoneInfo("Europe/Lisbon")
DB_PATH = "maganalysis.db"


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "MAGANALYSIS online.\n\n"
        "/catalyst ADD <TICKER> <kind> <label...> [YYYY-MM-DD]\n"
        "   (earnings: date optional — omit it and use SYNC to auto-fetch)\n"
        "   (deadline/regulatory: date required)\n"
        "/catalyst LIST\n"
        "/catalyst SYNC   — fetch/update earnings dates from Yahoo\n"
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
        for cid, ticker, label, ev_date_str, kind, estimated in rows:
            if not ev_date_str:
                tag = "pending sync"
                shown_date = "—"
            else:
                ev = date.fromisoformat(ev_date_str)
                days = (ev - today).days
                tag = f"{days}d" if days >= 0 else "past"
                if estimated:
                    tag += ", est."
                shown_date = ev_date_str
            lines.append(f"`{cid}` {ticker} — {shown_date} ({tag}) — {kind}\n   {label}")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    elif sub == "DEL":
        if len(args) < 2 or not args[1].isdigit():
            await update.message.reply_text("Usage: /catalyst DEL <id>")
            return
        ok = catalysts.delete_catalyst(conn, int(args[1]), chat_id)
        await update.message.reply_text("Deleted." if ok else "Not found.")

    elif sub == "SYNC":
        rows = catalysts.list_earnings_for_sync(conn, chat_id)
        if not rows:
            await update.message.reply_text("No earnings catalysts to sync.")
            return
        await update.message.reply_text(f"Syncing {len(rows)} ticker(s) from Yahoo...")
        updated, unchanged, failed = [], [], []
        for cid, ticker, old_date in rows:
            try:
                new_date, est = fetch_next_earnings(ticker)
            except Exception as e:
                log.warning("sync failed for %s: %s", ticker, e)
                new_date = None
            if new_date is None:
                failed.append(ticker)
                continue
            new_iso = new_date.isoformat()
            if new_iso != old_date:
                catalysts.update_date(conn, cid, new_date, est)
                arrow = f"{old_date or '—'} → {new_iso}"
                updated.append(f"{ticker}: {arrow}")
            else:
                unchanged.append(ticker)

        parts = []
        if updated:
            parts.append("*Updated:*\n" + "\n".join(updated))
        if unchanged:
            parts.append("*Unchanged:* " + ", ".join(unchanged))
        if failed:
            parts.append("*No data:* " + ", ".join(failed) + "\n_(set date manually)_")
        await update.message.reply_text("\n\n".join(parts), parse_mode="Markdown")

    elif sub == "ADD":
        # /catalyst ADD HIMS earnings Q2 - decisive GLP-1 test [2026-08-10]
        if len(args) < 4:
            await update.message.reply_text(
                "Usage: /catalyst ADD <TICKER> <kind> <label...> [YYYY-MM-DD]"
            )
            return
        ticker, kind = args[1], args[2].lower()
        if kind not in VALID_KINDS:
            await update.message.reply_text(
                f"Invalid kind. Use: {', '.join(sorted(VALID_KINDS))}"
            )
            return

        # Trailing token may be a date; if it parses, treat it as the date.
        rest = args[3:]
        ev_date = None
        maybe_date = rest[-1]
        try:
            ev_date = date.fromisoformat(maybe_date)
            rest = rest[:-1]
        except ValueError:
            pass

        label = " ".join(rest)
        if not label:
            await update.message.reply_text("Label cannot be empty.")
            return

        if ev_date is None and kind != "earnings":
            await update.message.reply_text(
                f"{kind} catalysts need a date (no auto-fetch source). "
                "Add YYYY-MM-DD at the end."
            )
            return

        cid = catalysts.add_catalyst(
            conn, Catalyst(ticker, label, ev_date, kind), chat_id
        )
        if ev_date:
            await update.message.reply_text(
                f"Added `{cid}`: {ticker.upper()} {ev_date.isoformat()}",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text(
                f"Added `{cid}`: {ticker.upper()} (earnings, no date) — "
                "run /catalyst SYNC to fetch it.",
                parse_mode="Markdown",
            )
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
