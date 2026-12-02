"""Unit tests for the pure DAG validator, planner, and async executor."""

from __future__ import annotations

import asyncio

import pytest

from app.engine import (
    CycleDetectedError,
    DAGExecutor,
    RunStatus,
    TaskSpec,
    TaskStatus,
    ValidationError,
    plan_dry_run,
    validate_dag,
)


def make_default_specs(t4_ms: int = 500) -> list[TaskSpec]:
    """Build the 6 FinBatch default tasks with configurable T4 duration."""
    return [
        TaskSpec("T1", "行情数据同步", "", 800, ()),
        TaskSpec("T2", "交易流水清洗", "", 1200, ("T1",)),
        TaskSpec("T3", "账户持仓核算", "", 1500, ("T1",)),
        TaskSpec("T4", "高风险交易规则扫描", "", t4_ms, ("T2", "T3"), is_dynamic=True),
        TaskSpec("T5", "资金流动性评估", "", 1000, ("T3",)),
        TaskSpec("T6", "日终风控报表归档", "", 600, ("T4", "T5")),
    ]


def test_validate_dag_returns_topological_order() -> None:
    specs = make_default_specs()
    order = validate_dag(specs)
    assert order.index("T1") < order.index("T2")
    assert order.index("T1") < order.index("T3")
    assert order.index("T2") < order.index("T4")
    assert order.index("T3") < order.index("T4")
    assert order.index("T3") < order.index("T5")
    assert order.index("T4") < order.index("T6")
    assert order.index("T5") < order.index("T6")


def test_cycle_detection_returns_exact_cycle_path() -> None:
    specs = [
        TaskSpec("T1", "行情数据同步", "", 800, ("T6",)),
        TaskSpec("T2", "交易流水清洗", "", 1200, ("T1",)),
        TaskSpec("T3", "账户持仓核算", "", 1500, ("T1",)),
        TaskSpec("T4", "高风险交易规则扫描", "", 500, ("T2", "T3")),
        TaskSpec("T5", "资金流动性评估", "", 1000, ("T3",)),
        TaskSpec("T6", "日终风控报表归档", "", 600, ("T4", "T5")),
    ]
    with pytest.raises(CycleDetectedError) as exc_info:
        validate_dag(specs)

    cycle = exc_info.value.cycle_path
    assert cycle[0] == cycle[-1]
    assert len(cycle) >= 4
    assert "T1" in cycle and "T6" in cycle


def test_self_dependency_cycle_detected() -> None:
    specs = [TaskSpec("T1", "Self", "", 100, ("T1",))]
    with pytest.raises(CycleDetectedError) as exc_info:
        validate_dag(specs)
    assert exc_info.value.cycle_path == ["T1", "T1"]


def test_unknown_dependency_rejected() -> None:
    specs = [TaskSpec("T1", "Bad", "", 100, ("T99",))]
    with pytest.raises(ValidationError) as exc_info:
        validate_dag(specs)
    assert exc_info.value.code == "UNKNOWN_DEPENDENCY"


def test_validator_rejects_empty_duplicate_and_negative_duration() -> None:
    with pytest.raises(ValidationError) as empty_err:
        validate_dag([])
    assert empty_err.value.code == "EMPTY_TASKS"

    with pytest.raises(ValidationError) as dup_err:
        validate_dag([TaskSpec("T1", "A", "", 10, ()), TaskSpec("T1", "B", "", 10, ())])
    assert dup_err.value.code == "DUPLICATE_TASK_ID"

    with pytest.raises(ValidationError) as neg_err:
        validate_dag([TaskSpec("T1", "A", "", -5, ())])
    assert neg_err.value.code == "INVALID_DURATION"

    # Duplicate dependencies on same node are safely deduplicated
    order = validate_dag(
        [TaskSpec("T1", "A", "", 10, ()), TaskSpec("T2", "B", "", 10, ("T1", "T1"))]
    )
    assert order == ["T1", "T2"]


def test_planner_and_executor_validate_workers_and_root_failure() -> None:
    specs = make_default_specs()
    with pytest.raises(ValidationError) as plan_err:
        plan_dry_run(specs, max_workers=0)
    assert plan_err.value.code == "INVALID_WORKERS"

    with pytest.raises(ValidationError) as exec_w_err:
        DAGExecutor("RUN-BAD-W", specs, max_workers=0)
    assert exec_w_err.value.code == "INVALID_WORKERS"

    with pytest.raises(ValidationError) as exec_f_err:
        DAGExecutor("RUN-BAD-F", specs, max_workers=2, fail_node_id="T99")
    assert exec_f_err.value.code == "INVALID_FAIL_NODE"

    # Root failure (T1) causes RunStatus.FAILED and skips T2-T6
    tiny = [
        TaskSpec("T1", "Root", "", 30, ()),
        TaskSpec("T2", "Child", "", 30, ("T1",)),
        TaskSpec("T3", "Grandchild", "", 30, ("T2",)),
    ]
    res = asyncio.run(DAGExecutor("RUN-ROOT-FAIL", tiny, max_workers=2, fail_node_id="T1").execute())
    assert res.status == RunStatus.FAILED
    assert res.nodes["T1"].status == TaskStatus.FAILED
    assert res.nodes["T2"].status == TaskStatus.SKIPPED
    assert res.nodes["T3"].status == TaskStatus.SKIPPED


def test_dry_run_serial_vs_parallel_and_critical_path() -> None:
    # T1=800, T2=1200, T3=1500, T4=500, T5=1000, T6=600 -> Serial=5600
    # Unconstrained CPM critical path: T1(800) -> T3(1500) -> T5(1000) -> T6(600) = 3900
    specs = make_default_specs(t4_ms=500)
    plan_w2 = plan_dry_run(specs, max_workers=2)
    assert plan_w2.serial_total_ms == 5600
    assert plan_w2.parallel_total_ms == 3900
    assert plan_w2.theoretical_min_ms == 3900
    assert plan_w2.cpm_critical_path == ["T1", "T3", "T5", "T6"]
    assert plan_w2.critical_path == ["T1", "T3", "T5", "T6"]
    assert plan_w2.time_saved_ms == 1700

    # Under max_workers=1, parallel collapses to serial total
    plan_w1 = plan_dry_run(specs, max_workers=1)
    assert plan_w1.parallel_total_ms == 5600
    assert plan_w1.speedup_ratio == 1.0
    assert plan_w1.cpm_critical_path == ["T1", "T3", "T5", "T6"]
    assert len(plan_w1.critical_path) == 6


def test_dry_run_critical_path_shifts_when_t4_dominates() -> None:
    # When T4=1400 > T5=1000, critical path becomes T1 -> T3 -> T4 -> T6 (4300 ms)
    specs = make_default_specs(t4_ms=1400)
    plan = plan_dry_run(specs, max_workers=2)
    assert plan.parallel_total_ms == 4300
    assert plan.cpm_critical_path == ["T1", "T3", "T4", "T6"]


def test_executor_respects_dependencies_and_fault_circuit_breaker() -> None:
    """When T2 fails, T4 and T6 must be SKIPPED while T1, T3, T5 complete SUCCESS."""
    fast_specs = [
        TaskSpec("T1", "行情数据同步", "", 40, ()),
        TaskSpec("T2", "交易流水清洗", "", 60, ("T1",)),
        TaskSpec("T3", "账户持仓核算", "", 120, ("T1",)),
        TaskSpec("T4", "高风险交易规则扫描", "", 50, ("T2", "T3")),
        TaskSpec("T5", "资金流动性评估", "", 50, ("T3",)),
        TaskSpec("T6", "日终风控报表归档", "", 40, ("T4", "T5")),
    ]
    events: list[dict] = []

    async def on_event(ev: dict) -> None:
        events.append(ev)

    executor = DAGExecutor(
        run_id="RUN-TEST-FAIL",
        tasks=fast_specs,
        max_workers=2,
        fail_node_id="T2",
        on_event=on_event,
    )
    result = asyncio.run(executor.execute())

    assert result.status == RunStatus.PARTIAL_FAILED
    assert result.nodes["T1"].status == TaskStatus.SUCCESS
    assert result.nodes["T2"].status == TaskStatus.FAILED
    assert result.nodes["T3"].status == TaskStatus.SUCCESS
    assert result.nodes["T4"].status == TaskStatus.SKIPPED
    assert result.nodes["T5"].status == TaskStatus.SUCCESS
    assert result.nodes["T6"].status == TaskStatus.SKIPPED

    # Verify T4 and T6 were skipped BEFORE T5 even started (immediate circuit-breaker)
    event_types = [(e["type"], e.get("task_id")) for e in events]
    assert ("node_skipped", "T4") in event_types
    assert ("node_skipped", "T6") in event_types
    assert event_types.index(("node_failed", "T2")) < event_types.index(("node_skipped", "T4"))


def test_executor_enforces_max_workers_limit() -> None:
    """With max_workers=1, no two tasks may overlap in RUNNING state."""
    fast_specs = [
        TaskSpec("T1", "A", "", 30, ()),
        TaskSpec("T2", "B", "", 50, ("T1",)),
        TaskSpec("T3", "C", "", 50, ("T1",)),
    ]
    active_count = 0
    peak_concurrency = 0

    async def on_event(ev: dict) -> None:
        nonlocal active_count, peak_concurrency
        if ev["type"] == "node_started":
            active_count += 1
            peak_concurrency = max(peak_concurrency, active_count)
        elif ev["type"] in ("node_succeeded", "node_failed"):
            active_count -= 1

    executor = DAGExecutor(
        run_id="RUN-TEST-W1",
        tasks=fast_specs,
        max_workers=1,
        on_event=on_event,
    )
    result = asyncio.run(executor.execute())

    assert result.status == RunStatus.SUCCESS
    assert peak_concurrency == 1
