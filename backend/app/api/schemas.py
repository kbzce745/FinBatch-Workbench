"""Pydantic schemas for the FinBatch Workbench REST API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class InitRequest(BaseModel):
    """Parameters for resetting and seeding simulated transactions."""

    tx_count: int = Field(default=3000, ge=1000, le=5000, description="生成模拟交易流水条数")


class CsvImportRequest(BaseModel):
    """Payload for importing financial transaction records from raw CSV text."""

    filename: str = Field(default="transactions.csv", max_length=120)
    csv_text: str = Field(min_length=1)


class TaskUpdateItem(BaseModel):
    """Editable properties of a single DAG task."""

    id: str
    name: str | None = None
    description: str | None = None
    estimated_ms: int = Field(ge=0, le=60000)
    dependencies: list[str] = Field(default_factory=list)


class TasksUpdateRequest(BaseModel):
    """Batch update payload for DAG tasks."""

    tasks: list[TaskUpdateItem]


class DryRunRequest(BaseModel):
    """Input payload for dry-run evaluation."""

    max_workers: int = Field(default=2, ge=1, le=16)
    tasks: list[TaskUpdateItem] | None = None


class StartRunRequest(BaseModel):
    """Input payload for starting an asynchronous DAG execution."""

    max_workers: int = Field(default=2, ge=1, le=16)
    fail_node_id: str | None = None
    tasks: list[TaskUpdateItem] | None = None


class TaskScheduleResponse(BaseModel):
    """Serialized schedule timing for one task."""

    task_id: str
    name: str
    estimated_ms: int
    dependencies: list[str]
    level: int
    earliest_start_ms: int
    earliest_finish_ms: int
    latest_start_ms: int
    latest_finish_ms: int
    slack_ms: int
    scheduled_start_ms: int
    scheduled_end_ms: int
    worker_slot: int
    is_critical: bool
    is_effective_critical: bool


class DryRunResponse(BaseModel):
    """Complete dry-run evaluation output."""

    max_workers: int
    serial_total_ms: int
    parallel_total_ms: int
    theoretical_min_ms: int
    time_saved_ms: int
    speedup_ratio: float
    critical_path: list[str]
    cpm_critical_path: list[str]
    topo_order: list[str]
    schedule: list[TaskScheduleResponse]
    meta: dict[str, Any] = Field(default_factory=dict)
