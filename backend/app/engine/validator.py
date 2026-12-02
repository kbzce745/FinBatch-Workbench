"""DAG structural validation and cycle detection with exact cycle path extraction."""

from __future__ import annotations

import heapq
from collections import defaultdict

from .models import CycleDetectedError, TaskSpec, ValidationError


def validate_dag(tasks: list[TaskSpec]) -> list[str]:
    """Validate DAG integrity and return a deterministic topological order.

    Validations performed:
    1. Task list is non-empty and IDs are unique.
    2. Durations are non-negative.
    3. All referenced dependencies exist.
    4. No self-loops or multi-node cycles exist (Kahn's algorithm + DFS cycle trace).

    Returns:
        List of task IDs in deterministic topological execution order.

    Raises:
        ValidationError: On empty graph, duplicate IDs, negative duration, or unknown deps.
        CycleDetectedError: When a dependency cycle is detected, carrying the exact cycle path.
    """
    if not tasks:
        raise ValidationError("任务列表不能为空", code="EMPTY_TASKS")

    task_map: dict[str, TaskSpec] = {}
    for task in tasks:
        if task.id in task_map:
            raise ValidationError(f"存在重复的任务编号：{task.id}", code="DUPLICATE_TASK_ID")
        if task.estimated_ms < 0:
            raise ValidationError(
                f"任务 {task.id} 的预估耗时不能为负数（当前：{task.estimated_ms} ms）",
                code="INVALID_DURATION",
            )
        task_map[task.id] = task

    dependents: dict[str, list[str]] = defaultdict(list)
    in_degree: dict[str, int] = {task.id: 0 for task in tasks}

    for task in tasks:
        seen_deps: set[str] = set()
        for dep_id in task.dependencies:
            if dep_id == task.id:
                raise CycleDetectedError([task.id, task.id])
            if dep_id not in task_map:
                raise ValidationError(
                    f"任务 {task.id} 依赖了不存在的前置任务：{dep_id}",
                    code="UNKNOWN_DEPENDENCY",
                )
            if dep_id in seen_deps:
                continue
            seen_deps.add(dep_id)
            dependents[dep_id].append(task.id)
            in_degree[task.id] += 1

    # Kahn's algorithm with min-heap for deterministic ordering (T1, T2, ...)
    ready_heap: list[str] = [tid for tid, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready_heap)
    topo_order: list[str] = []

    while ready_heap:
        current = heapq.heappop(ready_heap)
        topo_order.append(current)
        for nxt in sorted(dependents[current]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(ready_heap, nxt)

    if len(topo_order) != len(tasks):
        remaining = {tid for tid, deg in in_degree.items() if deg > 0}
        cycle_path = _extract_cycle_path(remaining, dependents)
        raise CycleDetectedError(cycle_path)

    return topo_order


def _extract_cycle_path(
    remaining_nodes: set[str],
    dependents: dict[str, list[str]],
) -> list[str]:
    """Extract a concrete cycle path in execution-flow direction (prereq -> dependent)."""
    state: dict[str, int] = {node: 0 for node in remaining_nodes}  # 0=unvisited, 1=visiting, 2=done
    stack: list[str] = []
    index_in_stack: dict[str, int] = {}

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        index_in_stack[node] = len(stack)
        stack.append(node)

        for nxt in sorted(dependents.get(node, [])):
            if nxt not in remaining_nodes:
                continue
            if state[nxt] == 1:
                start_idx = index_in_stack[nxt]
                return stack[start_idx:] + [nxt]
            if state[nxt] == 0:
                found = dfs(nxt)
                if found is not None:
                    return found

        stack.pop()
        index_in_stack.pop(node, None)
        state[node] = 2
        return None

    for candidate in sorted(remaining_nodes):
        if state[candidate] == 0:
            found = dfs(candidate)
            if found is not None:
                return found

    # Fallback (should never happen if remaining_nodes is non-empty)
    fallback = sorted(remaining_nodes)
    return fallback + [fallback[0]]
