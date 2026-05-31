"""Catalyst storage and data model for MAGANALYSIS."""
import sqlite3
from datetime import date, datetime
from dataclasses import dataclass

VALID_KINDS = {"earnings", "regulatory", "deadline"}


@dataclass
class Catalyst:
    ticker: str
    label: str
    event_date: date
    kind: str  # earnings | regulatory | deadline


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
            event_date TEXT NOT NULL,
            kind TEXT NOT NULL,
            chat_id INTEGER NOT NULL,
            UNIQUE(ticker, event_date, chat_id)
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
        "INSERT OR REPLACE INTO catalysts (ticker, label, event_date, kind, chat_id) "
        "VALUES (?, ?, ?, ?, ?)",
        (c.ticker.upper(), c.label, c.event_date.isoformat(), c.kind, chat_id),
    )
    conn.commit()
    return cur.lastrowid


def list_catalysts(conn: sqlite3.Connection, chat_id: int):
    return conn.execute(
        "SELECT id, ticker, label, event_date, kind FROM catalysts "
        "WHERE chat_id=? ORDER BY event_date",
        (chat_id,),
    ).fetchall()


def delete_catalyst(conn: sqlite3.Connection, catalyst_id: int, chat_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM catalysts WHERE id=? AND chat_id=?", (catalyst_id, chat_id)
    )
    conn.commit()
    return cur.rowcount > 0
