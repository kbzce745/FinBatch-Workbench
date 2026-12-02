"""Application orchestration service bridging storage, DAG engine, and SSE streaming."""

from __future__ import annotations

import asyncio
from pathlib import Path
import uuid
from datetime import datetime, timezone
from typing import Any

from app.engine import DAGExecutor, DryRunPlan, RunStatus, TaskSpec, ValidationError, plan_dry_run
from app.storage.csv_importer import parse_transactions_csv
from app.storage.repository import WorkbenchRepository

from .event_bus import RunEventBus
from .risk_scanner import RiskScanner

PUBLIC_PAYSIM_SAMPLE_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "samples" / "paysim_hf_sample.csv"
)


class WorkbenchService:
    """Coordinates data preparation, dry-run planning, and async DAG execution."""

    def __init__(
        self,
        repository: WorkbenchRepository,
        risk_scanner: RiskScanner,
        event_bus: RunEventBus,
    ) -> None:
        self.repository = repository
        self.risk_scanner = risk_scanner
        self.event_bus = event_bus
        self._active_runs: dict[str, asyncio.Task[None]] = {}
        self._live_snapshots: dict[str, dict[str, Any]] = {}

    def initialize_on_startup(self, default_tx_count: int = 3000) -> dict[str, Any]:
        """Ensure SQLite contains initial transactions and the 6 preset tasks."""
        counts = self.repository.ensure_initialized(default_tx_count=default_tx_count)
        return {
            "counts": counts,
            "stats": self.repository.get_transaction_stats(),
        }

    def reset_data(self, tx_count: int = 3000) -> dict[str, Any]:
        """Regenerate simulated financial data and restore default DAG tasks."""
        result = self.repository.reset_all(tx_count=tx_count)
        return {
            **result,
            "stats": self.repository.get_transaction_stats(),
            "tasks": self.get_tasks_with_dynamic_estimates(),
        }

    def import_transactions_csv(
        self,
        csv_text: str,
        filename: str = "uploaded.csv",
        source_label: str | None = None,
    ) -> dict[str, Any]:
        """Parse and persist transactions from an uploaded or bundled CSV dataset."""
        records, detected_format = parse_transactions_csv(csv_text)
        label = source_label or (
            f"PaySim CSV ({filename})" if detected_format == "paysim" else f"CSV 导入 ({filename})"
        )
        imported_count = self.repository.replace_transactions(records, source_label=label)
        return {
            "imported_count": imported_count,
            "detected_format": detected_format,
            "data_source": label,
            "stats": self.repository.get_transaction_stats(),
            "tasks": self.get_tasks_with_dynamic_estimates(),
        }

    def load_public_paysim_sample(self) -> dict[str, Any]:
        """Load the bundled 2,000-row Hugging Face PaySim public financial dataset sample."""
        if not PUBLIC_PAYSIM_SAMPLE_PATH.is_file():
            raise ValidationError(
                "未找到内置 PaySim 公开样本文件，请检查 backend/data/samples/paysim_hf_sample.csv",
                code="SAMPLE_NOT_FOUND",
            )
        csv_text = PUBLIC_PAYSIM_SAMPLE_PATH.read_text(encoding="utf-8")
        return self.import_transactions_csv(
            csv_text=csv_text,
            filename=PUBLIC_PAYSIM_SAMPLE_PATH.name,
            source_label="PaySim 公开集 (HF)",
        )

    def reset_tasks(self) -> list[dict[str, Any]]:
        """Restore the 6 default tasks without wiping transactions."""
        self.repository.reset_tasks_to_default()
        return self.get_tasks_with_dynamic_estimates()

    def get_tasks_with_dynamic_estimates(self) -> list[dict[str, Any]]:
        """Return tasks with T4's dynamically computed duration and rationale."""
        tasks = self.repository.get_tasks()
        stats = self.repository.get_transaction_stats()
        t4_est, t4_note = self.risk_scanner.estimate_duration_ms(stats["total_count"])

        enriched: list[dict[str, Any]] = []
        for task in tasks:
            item = dict(task)
            if item["is_dynamic"]:
                item["estimated_ms"] = t4_est
                item["estimate_note"] = t4_note
            else:
                item["estimate_note"] = None
            enriched.append(item)
        return enriched

    def update_tasks(self, updated_tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Persist task edits (durations and dependencies)."""
        existing = {t["id"]: t for t in self.repository.get_tasks()}
        merged: list[dict[str, Any]] = []
        for idx, item in enumerate(updated_tasks, start=1):
            base = existing.get(item["id"], {})
            merged.append(
                {
                    "id": item["id"],
                    "sort_order": base.get("sort_order", idx),
                    "name": item.get("name") or base.get("name", item["id"]),
                    "description": item.get("description") or base.get("description", ""),
                    "estimated_ms": int(item["estimated_ms"]),
                    "dependencies": list(dict.fromkeys(item.get("dependencies", []))),
                }
            )
        self.repository.save_tasks(merged)
        return self.get_tasks_with_dynamic_estimates()

    def build_task_specs(
        self,
        task_overrides: list[dict[str, Any]] | None = None,
    ) -> list[TaskSpec]:
        """Convert persisted or overridden task dicts into immutable engine TaskSpecs."""
        source = (
            self._merge_overrides(task_overrides)
            if task_overrides is not None
            else self.get_tasks_with_dynamic_estimates()
        )
        return [
            TaskSpec(
                id=t["id"],
                name=t["name"],
                description=t.get("description", ""),
                estimated_ms=int(t["estimated_ms"]),
                dependencies=tuple(t.get("dependencies", [])),
                is_dynamic=bool(t.get("is_dynamic", False)),
                estimate_note=t.get("estimate_note"),
            )
            for t in source
        ]

    def evaluate_dry_run(
        self,
        max_workers: int,
        task_overrides: list[dict[str, Any]] | None = None,
    ) -> DryRunPlan:
        """Run cycle detection, critical path calculation, and constrained scheduling."""
        specs = self.build_task_specs(task_overrides=task_overrides)
        return plan_dry_run(specs, max_workers=max_workers)

    async def start_execution(
        self,
        max_workers: int,
        fail_node_id: str | None = None,
        task_overrides: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Validate DAG, create a persistent run record, and launch async execution."""
        specs = self.build_task_specs(task_overrides=task_overrides)
        run_id = f"RUN-{datetime.now(timezone.utc).strftime('%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        created_at = datetime.now(timezone.utc).isoformat()

        async def handle_event(event: dict[str, Any]) -> None:
            snapshot = self._live_snapshots.get(run_id)
            if snapshot is not None:
                if "node" in event and "task_id" in event:
                    snapshot["nodes"][event["task_id"]] = event["node"]
                if event["type"] == "run_completed":
                    snapshot["status"] = event["status"]
                    snapshot["actual_total_ms"] = event["actual_total_ms"]
                    snapshot["risk_report"] = event.get("risk_report")
            await self.event_bus.publish(run_id, event)

        async def handle_t4(_spec: TaskSpec) -> dict[str, Any]:
            return await self.risk_scanner.scan_transactions()

        async def handle_t5(spec: TaskSpec) -> dict[str, Any]:
            await asyncio.sleep(spec.estimated_ms / 1000.0)
            stats = await asyncio.to_thread(self.repository.get_transaction_stats)
            total_amt = float(stats.get("total_amount", 0.0))
            return {
                "mode": "liquidity_assessment",
                "lcr_ratio_pct": 134.8,
                "net_cash_exposure_cny": round(total_amt * 0.145, 2),
                "liquidity_status": "充裕（符合巴塞尔 III 监管阈值）",
            }

        async def handle_t6(spec: TaskSpec) -> dict[str, Any]:
            await asyncio.sleep(spec.estimated_ms / 1000.0)
            return {
                "mode": "eod_report_archived",
                "export_formats": ["csv", "json", "md"],
                "archive_ready": True,
            }

        # Instantiating DAGExecutor synchronously validates DAG & computes plan
        executor = DAGExecutor(
            run_id=run_id,
            tasks=specs,
            max_workers=max_workers,
            fail_node_id=fail_node_id,
            task_handlers={"T4": handle_t4, "T5": handle_t5, "T6": handle_t6},
            on_event=handle_event,
        )

        initial_snapshot: dict[str, Any] = {
            "run_id": run_id,
            "created_at": created_at,
            "status": RunStatus.RUNNING.value,
            "max_workers": max_workers,
            "fail_node_id": fail_node_id,
            "serial_estimated_ms": executor.plan.serial_total_ms,
            "parallel_estimated_ms": executor.plan.parallel_total_ms,
            "actual_total_ms": None,
            "t4_actual_ms": None,
            "nodes": {tid: node.to_dict() for tid, node in executor.nodes.items()},
            "risk_report": None,
        }
        self._live_snapshots[run_id] = initial_snapshot
        self.repository.upsert_run(initial_snapshot)

        async def runner() -> None:
            try:
                result = await executor.execute()
                t4_node = result.nodes.get("T4")
                t4_actual = (
                    t4_node.actual_ms
                    if t4_node is not None and t4_node.status.value == "SUCCESS"
                    else None
                )
                final_record = {
                    "run_id": run_id,
                    "created_at": created_at,
                    "status": result.status.value,
                    "max_workers": max_workers,
                    "fail_node_id": fail_node_id,
                    "serial_estimated_ms": result.serial_estimated_ms,
                    "parallel_estimated_ms": result.parallel_estimated_ms,
                    "actual_total_ms": result.actual_total_ms,
                    "t4_actual_ms": t4_actual,
                    "nodes": {tid: n.to_dict() for tid, n in result.nodes.items()},
                    "risk_report": result.risk_report,
                }
                self._live_snapshots[run_id] = final_record
                self.repository.upsert_run(final_record)
            finally:
                await self.event_bus.close(run_id)
                self._active_runs.pop(run_id, None)

        self._active_runs[run_id] = asyncio.create_task(runner())
        return initial_snapshot

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Return live in-memory snapshot if running, otherwise persisted SQLite record."""
        if run_id in self._live_snapshots:
            return self._live_snapshots[run_id]
        return self.repository.get_run(run_id)

    def list_runs(self, limit: int = 12) -> list[dict[str, Any]]:
        """List recent execution runs."""
        return self.repository.list_runs(limit=limit)

    def get_overview(self) -> dict[str, Any]:
        """Return dataset statistics and the latest completed risk report if available."""
        stats = self.repository.get_transaction_stats()
        runs = self.repository.list_runs(limit=10)
        latest_risk_report = next(
            (r["risk_report"] for r in runs if r.get("risk_report") is not None),
            None,
        )
        return {
            "stats": stats,
            "latest_risk_report": latest_risk_report,
            "recent_runs_count": len(runs),
        }

    def _merge_overrides(self, overrides: list[dict[str, Any]]) -> list[dict[str, Any]]:
        current = {t["id"]: t for t in self.get_tasks_with_dynamic_estimates()}
        merged: list[dict[str, Any]] = []
        for item in overrides:
            base = current.get(item["id"], {})
            is_dynamic = bool(base.get("is_dynamic", False))
            # Allow dynamic T4 to keep dynamic estimate unless explicitly overridden
            est = item.get("estimated_ms")
            if est is None:
                est = base.get("estimated_ms", 500)
            merged.append(
                {
                    "id": item["id"],
                    "name": item.get("name") or base.get("name", item["id"]),
                    "description": item.get("description") or base.get("description", ""),
                    "estimated_ms": int(est),
                    "is_dynamic": is_dynamic,
                    "estimate_note": base.get("estimate_note"),
                    "dependencies": list(item.get("dependencies", [])),
                }
            )
        return merged
