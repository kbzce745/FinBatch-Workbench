"""Dry-run DAG scheduling planner: CPM critical path and max_workers simulation."""

from __future__ import annotations

from collections import defaultdict

from .models import DryRunPlan, TaskScheduleItem, TaskSpec, ValidationError
from .validator import validate_dag


def plan_dry_run(tasks: list[TaskSpec], max_workers: int) -> DryRunPlan:
    """Evaluate DAG serial vs. parallel duration, critical path, and Gantt schedule.

    Computes both:
    1. Unconstrained Critical Path Method (CPM) metrics: ES, EF, LS, LF, Slack, and
       dependency-only critical path.
    2. Resource-constrained list schedule under ``max_workers`` using Critical Path
       Priority (remaining tail duration descending, then latest start ascending),
       producing exact start/end offsets, worker slot assignments, and the effective
       critical chain under the chosen concurrency cap.
    """
    if max_workers < 1:
        raise ValidationError("最大并发数 max_workers 必须大于等于 1", code="INVALID_WORKERS")

    topo_order = validate_dag(tasks)
    task_map: dict[str, TaskSpec] = {t.id: t for t in tasks}

    dependents: dict[str, list[str]] = defaultdict(list)
    deps_map: dict[str, list[str]] = {}
    for task in tasks:
        unique_deps = list(dict.fromkeys(task.dependencies))
        deps_map[task.id] = unique_deps
        for dep_id in unique_deps:
            dependents[dep_id].append(task.id)

    # 1. Topological level (for clean left-to-right DAG visualization)
    levels: dict[str, int] = {}
    for tid in topo_order:
        parents = deps_map[tid]
        levels[tid] = 0 if not parents else 1 + max(levels[p] for p in parents)

    # 2. Classical CPM forward & backward pass (infinite workers)
    es: dict[str, int] = {}
    ef: dict[str, int] = {}
    cpm_prev: dict[str, str | None] = {}

    for tid in topo_order:
        parents = deps_map[tid]
        if not parents:
            es[tid] = 0
            cpm_prev[tid] = None
        else:
            best_parent = max(parents, key=lambda p: (ef[p], -ord(p[0]), p))
            es[tid] = ef[best_parent]
            cpm_prev[tid] = best_parent
        ef[tid] = es[tid] + task_map[tid].estimated_ms

    theoretical_min_ms = max(ef.values(), default=0)

    ls: dict[str, int] = {}
    lf: dict[str, int] = {}
    for tid in reversed(topo_order):
        children = dependents.get(tid, [])
        if not children:
            lf[tid] = theoretical_min_ms
        else:
            lf[tid] = min(ls[c] for c in children)
        ls[tid] = lf[tid] - task_map[tid].estimated_ms

    slack: dict[str, int] = {tid: ls[tid] - es[tid] for tid in topo_order}

    # Canonical unconstrained CPM critical path
    cpm_critical_path = _extract_cpm_critical_path(
        topo_order=topo_order,
        ef=ef,
        cpm_prev=cpm_prev,
        theoretical_min_ms=theoretical_min_ms,
    )
    cpm_critical_set = set(cpm_critical_path)

    # 3. Resource-constrained event-driven list scheduling under max_workers
    remaining_tail = {tid: theoretical_min_ms - ls[tid] for tid in topo_order}
    unmet_deps = {tid: len(deps_map[tid]) for tid in topo_order}
    ready: list[str] = [tid for tid in topo_order if unmet_deps[tid] == 0]

    # Worker state: slot_idx -> (free_at_ms, last_task_id)
    worker_free_at: dict[int, int] = {slot: 0 for slot in range(max_workers)}
    worker_last_task: dict[int, str | None] = {slot: None for slot in range(max_workers)}
    free_slots: set[int] = set(range(max_workers))

    # Running tasks: task_id -> (end_ms, slot_idx)
    running: dict[str, tuple[int, int]] = {}
    sched_start: dict[str, int] = {}
    sched_end: dict[str, int] = {}
    assigned_slot: dict[str, int] = {}
    causal_pred: dict[str, str | None] = {}

    current_time = 0
    completed_count = 0
    total_tasks = len(tasks)

    while completed_count < total_tasks:
        # Sort ready tasks by critical-path priority: largest tail first, earliest LS, then ID
        ready.sort(key=lambda tid: (-remaining_tail[tid], ls[tid], tid))

        while ready and free_slots:
            tid = ready.pop(0)
            slot = min(free_slots)
            free_slots.remove(slot)

            parents = deps_map[tid]
            if parents:
                limiting_parent = max(parents, key=lambda p: (sched_end[p], p))
                dep_ready_at = sched_end[limiting_parent]
            else:
                limiting_parent = None
                dep_ready_at = 0

            w_ready_at = worker_free_at[slot]
            w_last_task = worker_last_task[slot]

            start_ms = max(current_time, dep_ready_at, w_ready_at)
            end_ms = start_ms + task_map[tid].estimated_ms

            if dep_ready_at >= w_ready_at:
                causal_pred[tid] = limiting_parent
            else:
                causal_pred[tid] = w_last_task

            sched_start[tid] = start_ms
            sched_end[tid] = end_ms
            assigned_slot[tid] = slot
            running[tid] = (end_ms, slot)

        if not running:
            break

        # Advance simulation clock to the earliest finishing task(s)
        next_time = min(end_ms for end_ms, _ in running.values())
        current_time = next_time

        finished_now = [tid for tid, (end_ms, _) in running.items() if end_ms == next_time]
        for tid in sorted(finished_now):
            end_ms, slot = running.pop(tid)
            worker_free_at[slot] = end_ms
            worker_last_task[slot] = tid
            free_slots.add(slot)
            completed_count += 1

            for child in dependents.get(tid, []):
                unmet_deps[child] -= 1
                if unmet_deps[child] == 0:
                    ready.append(child)

    serial_total_ms = sum(t.estimated_ms for t in tasks)
    parallel_total_ms = max(sched_end.values(), default=0)
    time_saved_ms = max(0, serial_total_ms - parallel_total_ms)
    speedup_ratio = (
        round(serial_total_ms / parallel_total_ms, 2) if parallel_total_ms > 0 else 1.0
    )

    # Backtrace effective critical chain under max_workers
    effective_critical_path = _extract_effective_critical_path(
        topo_order=topo_order,
        sched_end=sched_end,
        causal_pred=causal_pred,
        parallel_total_ms=parallel_total_ms,
    )
    effective_critical_set = set(effective_critical_path)

    schedule_items = [
        TaskScheduleItem(
            task_id=tid,
            name=task_map[tid].name,
            estimated_ms=task_map[tid].estimated_ms,
            dependencies=deps_map[tid],
            level=levels[tid],
            earliest_start_ms=es[tid],
            earliest_finish_ms=ef[tid],
            latest_start_ms=ls[tid],
            latest_finish_ms=lf[tid],
            slack_ms=slack[tid],
            scheduled_start_ms=sched_start[tid],
            scheduled_end_ms=sched_end[tid],
            worker_slot=assigned_slot[tid],
            is_critical=tid in cpm_critical_set,
            is_effective_critical=tid in effective_critical_set,
        )
        for tid in topo_order
    ]

    return DryRunPlan(
        max_workers=max_workers,
        serial_total_ms=serial_total_ms,
        parallel_total_ms=parallel_total_ms,
        theoretical_min_ms=theoretical_min_ms,
        time_saved_ms=time_saved_ms,
        speedup_ratio=speedup_ratio,
        critical_path=effective_critical_path,
        cpm_critical_path=cpm_critical_path,
        topo_order=topo_order,
        schedule=schedule_items,
    )


def _extract_cpm_critical_path(
    topo_order: list[str],
    ef: dict[str, int],
    cpm_prev: dict[str, str | None],
    theoretical_min_ms: int,
) -> list[str]:
    """Trace one canonical critical path from start to makespan."""
    terminal_candidates = [tid for tid in topo_order if ef[tid] == theoretical_min_ms]
    if not terminal_candidates:
        return []
    curr: str | None = terminal_candidates[0]
    path: list[str] = []
    while curr is not None:
        path.append(curr)
        curr = cpm_prev[curr]
    path.reverse()
    return path


def _extract_effective_critical_path(
    topo_order: list[str],
    sched_end: dict[str, int],
    causal_pred: dict[str, str | None],
    parallel_total_ms: int,
) -> list[str]:
    """Trace the effective critical chain under the resource-constrained schedule."""
    terminal_candidates = [tid for tid in topo_order if sched_end[tid] == parallel_total_ms]
    if not terminal_candidates:
        return []
    curr: str | None = terminal_candidates[0]
    path: list[str] = []
    visited: set[str] = set()
    while curr is not None and curr not in visited:
        visited.add(curr)
        path.append(curr)
        curr = causal_pred.get(curr)
    path.reverse()
    return path
