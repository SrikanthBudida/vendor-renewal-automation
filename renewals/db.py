"""SQLite schema."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    service        TEXT NOT NULL,
    category       TEXT NOT NULL DEFAULT 'Software',
    owner_name     TEXT NOT NULL,
    owner_email    TEXT NOT NULL,
    contract_value REAL NOT NULL DEFAULT 0,
    currency       TEXT NOT NULL DEFAULT 'USD',
    renewal_date   TEXT NOT NULL,
    term_months    INTEGER NOT NULL DEFAULT 12 CHECK (term_months > 0),
    auto_renew     INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
    notes          TEXT NOT NULL DEFAULT '',
    UNIQUE (name, service)
);

-- One row per (vendor, renewal cycle, milestone). The UNIQUE constraint is what
-- guarantees a reminder is never sent twice, even if the job runs many times a day.
CREATE TABLE IF NOT EXISTS reminders (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_id    INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    renewal_date TEXT NOT NULL,
    milestone    TEXT NOT NULL,           -- '60', '30', '15', '7' or 'overdue'
    sent_at      TEXT NOT NULL,
    recipient    TEXT NOT NULL,
    delivery     TEXT NOT NULL,           -- 'smtp' | 'dry-run'
    UNIQUE (vendor_id, renewal_date, milestone)
);

CREATE TABLE IF NOT EXISTS renewal_history (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_id        INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    old_renewal_date TEXT NOT NULL,
    new_renewal_date TEXT NOT NULL,
    renewed_at       TEXT NOT NULL,
    note             TEXT NOT NULL DEFAULT ''
);
"""


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
