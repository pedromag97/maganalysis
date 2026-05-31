"""Catalyst storage and data model for MAGANALYSIS."""
import sqlite3
from datetime import date, datetime
from dataclasses import dataclass

VALID_KINDS = {"earnings", "regulatory", "deadline"}


@dataclass
class Catalyst:
    ticker: str
    label: str
    event_date: date | None  # None = pending auto-fetch (earnings only)
    kind: str  # earnings | regulatory | deadline
    estimated: bool = False


def get_conn(path: str = "maganalysis.db") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS catalysts (
            id INTEGER PRIMARY KEY,
            ticker TEXT NOT NULL,
            label TEXT NOT NULL,
            event_date TEXT,
            kind TEXT NOT NULL,
            chat_id INTEGER NOT NULL,
            estimated INTEGER NOT NULL DEFAULT 0,
            UNIQUE(ticker, kind, chat_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS catalyst_alerts_sent (
            catalyst_id INTEGER,
            days_before INTEGER,
            sent_at TEXT,
            PRIMARY KEY (catalyst_id, days_before),
            FOREIGN KEY (catalyst_id) REFERENCES catalysts(id) ON DELETE CASCADE
        )
    """)
    conn.commit()


def add_catalyst(conn: sqlite3.Connection, c: Catalyst, chat_id: int) -> int:
    cur = conn.execute(
        "INSERT OR REPLACE INTO catalysts "
        "(ticker, label, event_date, kind, chat_id, estimated) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            c.ticker.upper(),
            c.label,
            c.event_date.isoformat() if c.event_date else None,
            c.kind,
            chat_id,
            1 if c.estimated else 0,
        ),
    )
    conn.commit()
    return cur.lastrowid


def list_catalysts(conn: sqlite3.Connection, chat_id: int):
    return conn.execute(
        "SELECT id, ticker, label, event_date, kind, estimated FROM catalysts "
        "WHERE chat_id=? ORDER BY event_date IS NULL, event_date",
        (chat_id,),
    ).fetchall()


def delete_catalyst(conn: sqlite3.Connection, catalyst_id: int, chat_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM catalysts WHERE id=? AND chat_id=?", (catalyst_id, chat_id)
    )
    conn.commit()
    return cur.rowcount > 0


def list_earnings_for_sync(conn: sqlite3.Connection, chat_id: int):
    """All earnings catalysts for a chat — these are the auto-fetchable ones."""
    return conn.execute(
        "SELECT id, ticker, event_date FROM catalysts "
        "WHERE chat_id=? AND kind='earnings'",
        (chat_id,),
    ).fetchall()


def update_date(conn: sqlite3.Connection, catalyst_id: int,
                new_date: date, estimated: bool) -> None:
    """Set a catalyst's date and clear stale alert records if the date moved."""
    old = conn.execute(
        "SELECT event_date FROM catalysts WHERE id=?", (catalyst_id,)
    ).fetchone()
    old_date = old[0] if old else None
    new_iso = new_date.isoformat()

    conn.execute(
        "UPDATE catalysts SET event_date=?, estimated=? WHERE id=?",
        (new_iso, 1 if estimated else 0, catalyst_id),
    )
    # If the date changed, wipe sent-alert history so the new date alerts fresh.
    if old_date != new_iso:
        conn.execute(
            "DELETE FROM catalyst_alerts_sent WHERE catalyst_id=?", (catalyst_id,)
        )
    conn.commit()
