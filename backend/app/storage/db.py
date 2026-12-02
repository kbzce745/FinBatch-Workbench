"""SQLite database connection and schema management."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS transactions (
    tx_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    tx_type TEXT NOT NULL,
    amount REAL NOT NULL,
    risk_level TEXT NOT NULL,
    tx_time TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tx_risk_amount ON transactions (risk_level, amount);
CREATE INDEX IF NOT EXISTS idx_tx_account ON transactions (account_id);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    sort_order INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    estimated_ms INTEGER NOT NULL,
    is_dynamic INTEGER NOT NULL DEFAULT 0,
    dependencies_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    max_workers INTEGER NOT NULL,
    fail_node_id TEXT,
    serial_estimated_ms INTEGER NOT NULL,
    parallel_estimated_ms INTEGER NOT NULL,
    actual_total_ms INTEGER,
    t4_actual_ms INTEGER,
    nodes_json TEXT NOT NULL,
    risk_report_json TEXT
);

CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    """Thin SQLite wrapper providing scoped connections and schema bootstrap."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection configured with row dict access and auto-commit."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
