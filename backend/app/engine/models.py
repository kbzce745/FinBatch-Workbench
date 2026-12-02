"""Domain models and state definitions for the DAG scheduling engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskStatus(str, Enum):
    """Strict lifecycle state machine for an individual DAG task node."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class RunStatus(str, Enum):
    """Aggregate lifecycle state for a batch execution run."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    PARTIAL_FAILED = "PARTIAL_FAILED"
    FAILED = "FAILED"


class ValidationError(ValueError):
    """Raised when the DAG definition is structurally invalid."""

    def __init__(self, message: str, code: str = "INVALID_DAG") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class CycleDetectedError(ValidationError):
    """Raised when a circular dependency exists in the DAG."""

    def __init__(self, cycle_path: list[str]) -> None:
        path_display = " → ".join(cycle_path)
        message = f"检测到循环依赖，无法调度：{path_display}"
        super().__init__(message=message, code="CYCLE_DETECTED")
        self.cycle_path = cycle_path


@dataclass(frozen=True)
class TaskSpec:
    """Immutable specification of a batch task node."""

    id: str
    name: str
    description: str
    estimated_ms: int
    dependencies: tuple[str, ...] = ()
    is_dynamic: bool = False
    estimate_note: str | None = None


@dataclass
class TaskScheduleItem:
    """Dry-run schedule timing and CPM metrics for a single task."""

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


@dataclass
class DryRunPlan:
    """Complete output of a dry-run scheduling evaluation."""

    max_workers: int
    serial_total_ms: int
    parallel_total_ms: int
    theoretical_min_ms: int
    time_saved_ms: int
    speedup_ratio: float
    critical_path: list[str]
    cpm_critical_path: list[str]
    topo_order: list[str]
    schedule: list[TaskScheduleItem]


@dataclass
class NodeExecutionState:
    """Mutable runtime state for a task node within a single run."""

    task_id: str
    name: str
    estimated_ms: int
    dependencies: list[str]
    status: TaskStatus = TaskStatus.PENDING
    actual_ms: int | None = None
    started_offset_ms: int | None = None
    ended_offset_ms: int | None = None
    worker_slot: int | None = None
    error_message: str | None = None
    skip_reason: str | None = None
    summary: dict[str, Any] | None = None
    is_dynamic: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize node state into a JSON-compatible dictionary."""
        return {
            "task_id": self.task_id,
            "name": self.name,
            "estimated_ms": self.estimated_ms,
            "dependencies": list(self.dependencies),
            "status": self.status.value,
            "actual_ms": self.actual_ms,
            "started_offset_ms": self.started_offset_ms,
            "ended_offset_ms": self.ended_offset_ms,
            "worker_slot": self.worker_slot,
            "error_message": self.error_message,
            "skip_reason": self.skip_reason,
            "summary": self.summary,
            "is_dynamic": self.is_dynamic,
        }


@dataclass
class ExecutionResult:
    """Final aggregate outcome of an asynchronous DAG run."""

    run_id: str
    status: RunStatus
    max_workers: int
    fail_node_id: str | None
    serial_estimated_ms: int
    parallel_estimated_ms: int
    actual_total_ms: int
    nodes: dict[str, NodeExecutionState] = field(default_factory=dict)
    risk_report: dict[str, Any] | None = None
