"""Repository abstraction isolating SQL queries from business services and routes."""

from __future__ import annotations

import json
from typing import Any

from .db import Database
from .seed import DEFAULT_TASKS, generate_transactions


class WorkbenchRepository:
    """Data access layer for transactions, DAG task configurations, and run records."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def ensure_initialized(self, default_tx_count: int = 3000) -> dict[str, int]:
        """Populate default tasks and transactions on first startup if tables are empty."""
        with self.db.connect() as conn:
            task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            tx_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]

        if task_count == 0:
            self.reset_tasks_to_default()
        if tx_count == 0:
            self.regenerate_transactions(default_tx_count)

        return self.get_counts()

    def get_counts(self) -> dict[str, int]:
        """Return total counts of transactions, tasks, and historical runs."""
        with self.db.connect() as conn:
            tx_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
            task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            run_count = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        return {
            "transactions": int(tx_count),
            "tasks": int(task_count),
            "runs": int(run_count),
        }

    def reset_all(self, tx_count: int = 3000, seed: int | None = None) -> dict[str, Any]:
        """Reset both tasks to default spec and regenerate simulated transactions."""
        self.reset_tasks_to_default()
        inserted = self.regenerate_transactions(tx_count, seed=seed)
        return {
            "transaction_count": inserted,
            "task_count": len(DEFAULT_TASKS),
        }

    def reset_tasks_to_default(self) -> list[dict[str, Any]]:
        """Restore the 6 preset FinBatch DAG tasks."""
        with self.db.connect() as conn:
            conn.execute("DELETE FROM tasks")
            conn.executemany(
                """
                INSERT INTO tasks (id, sort_order, name, description, estimated_ms, is_dynamic, dependencies_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        t["id"],
                        t["sort_order"],
                        t["name"],
                        t["description"],
                        int(t["estimated_ms"]),
                        1 if t["is_dynamic"] else 0,
                        json.dumps(t["dependencies"], ensure_ascii=False),
                    )
                    for t in DEFAULT_TASKS
                ],
            )
        return self.get_tasks()

    def regenerate_transactions(self, count: int = 3000, seed: int | None = None) -> int:
        """Replace all transactions with a freshly generated batch."""
        records = generate_transactions(count=count, seed=seed)
        return self.replace_transactions(records, source_label="SQLite 模拟流水")

    def replace_transactions(
        self,
        records: list[dict[str, Any]],
        source_label: str = "外部 CSV 导入",
    ) -> int:
        """Atomically replace all rows in transactions and record the dataset source label."""
        with self.db.connect() as conn:
            conn.execute("DELETE FROM transactions")
            conn.executemany(
                """
                INSERT INTO transactions (tx_id, account_id, tx_type, amount, risk_level, tx_time)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r["tx_id"],
                        r["account_id"],
                        r["tx_type"],
                        r["amount"],
                        r["risk_level"],
                        r["tx_time"],
                    )
                    for r in records
                ],
            )
            conn.execute(
                """
                INSERT INTO metadata (key, value) VALUES ('data_source', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (source_label,),
            )
        return len(records)

    def get_data_source(self) -> str:
        """Return the human-readable label of the currently loaded transaction dataset."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT value FROM metadata WHERE key = 'data_source'"
            ).fetchone()
        return str(row["value"]) if row is not None else "SQLite 模拟流水"

    def get_tasks(self) -> list[dict[str, Any]]:
        """Fetch all configured DAG tasks in canonical order."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, sort_order, name, description, estimated_ms, is_dynamic, dependencies_json
                FROM tasks
                ORDER BY sort_order ASC, id ASC
                """
            ).fetchall()

        return [
            {
                "id": row["id"],
                "sort_order": int(row["sort_order"]),
                "name": row["name"],
                "description": row["description"],
                "estimated_ms": int(row["estimated_ms"]),
                "is_dynamic": bool(row["is_dynamic"]),
                "dependencies": json.loads(row["dependencies_json"]),
            }
            for row in rows
        ]

    def save_tasks(self, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Persist updated task durations and dependencies."""
        with self.db.connect() as conn:
            for idx, task in enumerate(tasks, start=1):
                conn.execute(
                    """
                    UPDATE tasks
                    SET name = ?, description = ?, estimated_ms = ?, dependencies_json = ?, sort_order = ?
                    WHERE id = ?
                    """,
                    (
                        task["name"],
                        task.get("description", ""),
                        int(task["estimated_ms"]),
                        json.dumps(task["dependencies"], ensure_ascii=False),
                        int(task.get("sort_order", idx)),
                        task["id"],
                    ),
                )
        return self.get_tasks()

    def get_transaction_stats(self) -> dict[str, Any]:
        """Compute aggregate statistics over the transactions table."""
        with self.db.connect() as conn:
            summary_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_count,
                    COALESCE(SUM(amount), 0.0) AS total_amount,
                    COUNT(DISTINCT account_id) AS unique_accounts
                FROM transactions
                """
            ).fetchone()

            risk_rows = conn.execute(
                """
                SELECT risk_level, COUNT(*) AS cnt, COALESCE(SUM(amount), 0.0) AS amt
                FROM transactions
                GROUP BY risk_level
                """
            ).fetchall()

            type_rows = conn.execute(
                """
                SELECT tx_type, COUNT(*) AS cnt
                FROM transactions
                GROUP BY tx_type
                """
            ).fetchall()

        risk_distribution = {
            row["risk_level"]: {"count": int(row["cnt"]), "amount": round(float(row["amt"]), 2)}
            for row in risk_rows
        }
        type_distribution = {row["tx_type"]: int(row["cnt"]) for row in type_rows}

        return {
            "total_count": int(summary_row["total_count"]),
            "total_amount": round(float(summary_row["total_amount"]), 2),
            "unique_accounts": int(summary_row["unique_accounts"]),
            "risk_distribution": risk_distribution,
            "type_distribution": type_distribution,
            "data_source": self.get_data_source(),
        }

    def fetch_all_transactions(self) -> list[dict[str, Any]]:
        """Read all simulated transactions for real-time T4 risk rule evaluation."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT tx_id, account_id, tx_type, amount, risk_level, tx_time
                FROM transactions
                ORDER BY tx_time ASC, tx_id ASC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def upsert_run(self, record: dict[str, Any]) -> None:
        """Insert or update an execution run snapshot."""
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                    run_id, created_at, status, max_workers, fail_node_id,
                    serial_estimated_ms, parallel_estimated_ms, actual_total_ms,
                    t4_actual_ms, nodes_json, risk_report_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    actual_total_ms = excluded.actual_total_ms,
                    t4_actual_ms = excluded.t4_actual_ms,
                    nodes_json = excluded.nodes_json,
                    risk_report_json = excluded.risk_report_json
                """,
                (
                    record["run_id"],
                    record["created_at"],
                    record["status"],
                    int(record["max_workers"]),
                    record.get("fail_node_id"),
                    int(record["serial_estimated_ms"]),
                    int(record["parallel_estimated_ms"]),
                    record.get("actual_total_ms"),
                    record.get("t4_actual_ms"),
                    json.dumps(record["nodes"], ensure_ascii=False),
                    json.dumps(record["risk_report"], ensure_ascii=False)
                    if record.get("risk_report") is not None
                    else None,
                ),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Retrieve a single execution run record by run_id."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return self._deserialize_run(row)

    def list_runs(self, limit: int = 12) -> list[dict[str, Any]]:
        """List recent execution runs in reverse chronological order."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._deserialize_run(r) for r in rows]

    def get_latest_t4_actual_ms(self) -> int | None:
        """Fetch the most recent real execution duration of T4 for dynamic calibration."""
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT t4_actual_ms FROM runs
                WHERE t4_actual_ms IS NOT NULL
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()
        if row is None or row["t4_actual_ms"] is None:
            return None
        return int(row["t4_actual_ms"])

    @staticmethod
    def _deserialize_run(row: Any) -> dict[str, Any]:
        return {
            "run_id": row["run_id"],
            "created_at": row["created_at"],
            "status": row["status"],
            "max_workers": int(row["max_workers"]),
            "fail_node_id": row["fail_node_id"],
            "serial_estimated_ms": int(row["serial_estimated_ms"]),
            "parallel_estimated_ms": int(row["parallel_estimated_ms"]),
            "actual_total_ms": row["actual_total_ms"],
            "t4_actual_ms": row["t4_actual_ms"],
            "nodes": json.loads(row["nodes_json"]),
            "risk_report": json.loads(row["risk_report_json"])
            if row["risk_report_json"]
            else None,
        }
