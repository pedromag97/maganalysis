"""Daily catalyst check and alert dispatch for MAGANALYSIS."""
from datetime import date, datetime

# Warning windows (days before event) per catalyst kind.
# Deadlines/regulatory events are actionable well in advance, so they warn earlier.
WARNING_WINDOWS = {
    "earnings": [7, 3, 1, 0],
    "regulatory": [30, 14, 7, 3, 1, 0],
    "deadline": [30, 14, 7, 3, 1, 0],
}
DEFAULT_WINDOW = [7, 3, 1, 0]

EMOJI = {"earnings": "📊", "regulatory": "⚖️", "deadline": "⏰"}


def check_and_send(conn, bot_send, today: date = None) -> int:
    """Check all catalysts and dispatch due alerts. Returns count sent."""
    today = today or date.today()
    sent_count = 0

    rows = conn.execute(
        "SELECT id, ticker, label, event_date, kind, chat_id, estimated FROM catalysts"
    ).fetchall()

    for cid, ticker, label, ev_date_str, kind, chat_id, estimated in rows:
        if not ev_date_str:  # pending auto-fetch, no date yet
            continue
        ev_date = date.fromisoformat(ev_date_str)
        days_left = (ev_date - today).days

        if days_left < 0:
            continue

        windows = WARNING_WINDOWS.get(kind, DEFAULT_WINDOW)
        if days_left not in windows:
            continue

        already = conn.execute(
            "SELECT 1 FROM catalyst_alerts_sent WHERE catalyst_id=? AND days_before=?",
            (cid, days_left),
        ).fetchone()
        if already:
            continue

        when = "TODAY" if days_left == 0 else f"in {days_left} day{'s' if days_left > 1 else ''}"
        est_tag = " _(est.)_" if estimated else ""
        msg = (
            f"{EMOJI.get(kind, '🔔')} *{ticker} catalyst* — {when}\n"
            f"{label}\n"
            f"📅 {ev_date.strftime('%d/%m/%Y')}{est_tag}"
        )
        bot_send(chat_id, msg)
        sent_count += 1

        conn.execute(
            "INSERT INTO catalyst_alerts_sent (catalyst_id, days_before, sent_at) "
            "VALUES (?, ?, ?)",
            (cid, days_left, datetime.now().isoformat()),
        )
        conn.commit()

    return sent_count
