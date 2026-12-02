"""Asynchronous DAG execution engine with concurrency cap and circuit-breaker skipping."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from .models import (
    ExecutionResult,
    NodeExecutionState,
    RunStatus,
    TaskSpec,
    TaskStatus,
    ValidationError,
)
from .planner import plan_dry_run

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]
TaskHandler = Callable[[TaskSpec], Awaitable[dict[str, Any]]]


class SimulatedFailureError(RuntimeError):
    """Raised intentionally when fault injection is enabled for a node."""


class DAGExecutor:
    """Framework-agnostic async DAG executor with failure circuit-breaking."""

    def __init__(
        self,
        run_id: str,
        tasks: list[TaskSpec],
        max_workers: int,
        fail_node_id: str | None = None,
        task_handlers: dict[str, TaskHandler] | None = None,
        on_event: EventCallback | None = None,
    ) -> None:
        if max_workers < 1:
            raise ValidationError("最大并发数 max_workers 必须大于等于 1", code="INVALID_WORKERS")

        self.run_id = run_id
        self.tasks = tasks
        self.task_map: dict[str, TaskSpec] = {t.id: t for t in tasks}
        self.max_workers = max_workers
        self.fail_node_id = fail_node_id
        self.task_handlers = task_handlers or {}
        self.on_event = on_event

        if fail_node_id is not None and fail_node_id not in self.task_map:
            raise ValidationError(
                f"指定的模拟故障节点不存在：{fail_node_id}",
                code="INVALID_FAIL_NODE",
            )

        # Pre-validate DAG and compute baseline plan + priority order
        self.plan = plan_dry_run(tasks, max_workers=max_workers)
        self._priority_rank: dict[str, int] = {
            item.task_id: idx
            for idx, item in enumerate(
                sorted(
                    self.plan.schedule,
                    key=lambda s: (s.scheduled_start_ms, s.latest_start_ms, s.task_id),
                )
            )
        }

        self.deps_map: dict[str, list[str]] = {
            t.id: list(dict.fromkeys(t.dependencies)) for t in tasks
        }
        self.dependents: dict[str, list[str]] = defaultdict(list)
        for tid, deps in self.deps_map.items():
            for dep in deps:
                self.dependents[dep].append(tid)

        self.nodes: dict[str, NodeExecutionState] = {
            t.id: NodeExecutionState(
                task_id=t.id,
                name=t.name,
                estimated_ms=t.estimated_ms,
                dependencies=self.deps_map[t.id],
                status=TaskStatus.PENDING,
                is_dynamic=t.is_dynamic,
            )
            for t in tasks
        }
        self.risk_report: dict[str, Any] | None = None

    async def execute(self) -> ExecutionResult:
        """Run the full DAG asynchronously while enforcing concurrency and circuit-breaking."""
        run_start = time.perf_counter()
        free_slots: set[int] = set(range(self.max_workers))
        active: dict[asyncio.Task[tuple[str, int, dict[str, Any] | None, str | None]], str] = {}

        await self._emit(
            {
                "type": "run_started",
                "run_id": self.run_id,
                "max_workers": self.max_workers,
                "fail_node_id": self.fail_node_id,
                "offset_ms": 0,
                "message": f"批次任务启动（并发上限 {self.max_workers}"
                + (f"，故障注入：{self.fail_node_id}" if self.fail_node_id else "")
                + "）",
            }
        )

        while True:
            # Find all PENDING tasks whose dependencies are all SUCCESS
            ready = [
                tid
                for tid, state in self.nodes.items()
                if state.status == TaskStatus.PENDING
                and all(self.nodes[dep].status == TaskStatus.SUCCESS for dep in self.deps_map[tid])
            ]
            ready.sort(key=lambda tid: self._priority_rank.get(tid, 999))

            while ready and free_slots:
                tid = ready.pop(0)
                slot = min(free_slots)
                free_slots.remove(slot)

                state = self.nodes[tid]
                state.status = TaskStatus.RUNNING
                state.worker_slot = slot
                state.started_offset_ms = self._elapsed_ms(run_start)

                await self._emit(
                    {
                        "type": "node_started",
                        "run_id": self.run_id,
                        "task_id": tid,
                        "offset_ms": state.started_offset_ms,
                        "node": state.to_dict(),
                        "message": f"[{tid}] {state.name} 开始执行（Worker #{slot + 1}）",
                    }
                )

                coro = self._run_single_node(tid, slot)
                async_task = asyncio.create_task(coro)
                active[async_task] = tid

            if not active:
                break

            done, _ = await asyncio.wait(
                active.keys(),
                return_when=asyncio.FIRST_COMPLETED,
            )

            for finished_task in done:
                active.pop(finished_task)
                tid, slot, summary, error_message = finished_task.result()
                free_slots.add(slot)

                state = self.nodes[tid]
                state.ended_offset_ms = self._elapsed_ms(run_start)
                if state.started_offset_ms is not None:
                    state.actual_ms = max(1, state.ended_offset_ms - state.started_offset_ms)

                if error_message is None:
                    state.status = TaskStatus.SUCCESS
                    state.summary = summary
                    if summary and "risk_report" in summary:
                        self.risk_report = summary["risk_report"]
                    await self._emit(
                        {
                            "type": "node_succeeded",
                            "run_id": self.run_id,
                            "task_id": tid,
                            "offset_ms": state.ended_offset_ms,
                            "node": state.to_dict(),
                            "message": f"[{tid}] {state.name} 执行成功（耗时 {state.actual_ms} ms）",
                        }
                    )
                else:
                    state.status = TaskStatus.FAILED
                    state.error_message = error_message
                    await self._emit(
                        {
                            "type": "node_failed",
                            "run_id": self.run_id,
                            "task_id": tid,
                            "offset_ms": state.ended_offset_ms,
                            "node": state.to_dict(),
                            "message": f"[{tid}] {state.name} 执行失败：{error_message}",
                        }
                    )
                    await self._cascade_skip_downstream(tid, run_start)

        actual_total_ms = self._elapsed_ms(run_start)
        final_status = self._compute_run_status()

        result = ExecutionResult(
            run_id=self.run_id,
            status=final_status,
            max_workers=self.max_workers,
            fail_node_id=self.fail_node_id,
            serial_estimated_ms=self.plan.serial_total_ms,
            parallel_estimated_ms=self.plan.parallel_total_ms,
            actual_total_ms=actual_total_ms,
            nodes=self.nodes,
            risk_report=self.risk_report,
        )

        await self._emit(
            {
                "type": "run_completed",
                "run_id": self.run_id,
                "status": final_status.value,
                "actual_total_ms": actual_total_ms,
                "offset_ms": actual_total_ms,
                "risk_report": self.risk_report,
                "nodes": {tid: n.to_dict() for tid, n in self.nodes.items()},
                "message": (
                    f"批次调度完成（状态：{final_status.value}，实际总耗时 {actual_total_ms} ms）"
                ),
            }
        )
        return result

    async def _run_single_node(
        self,
        tid: str,
        slot: int,
    ) -> tuple[str, int, dict[str, Any] | None, str | None]:
        """Execute a single task node and return (tid, slot, summary, error_message)."""
        spec = self.task_map[tid]
        try:
            if tid == self.fail_node_id:
                # Run briefly so the UI clearly transitions PENDING -> RUNNING -> FAILED
                fail_delay_ms = min(spec.estimated_ms, max(260, int(spec.estimated_ms * 0.45)))
                await asyncio.sleep(fail_delay_ms / 1000.0)
                raise SimulatedFailureError(
                    f"节点 {tid}（{spec.name}）触发模拟故障异常，已终止并启动下游熔断"
                )

            handler = self.task_handlers.get(tid)
            if handler is not None:
                summary = await handler(spec)
                return tid, slot, summary, None

            await asyncio.sleep(spec.estimated_ms / 1000.0)
            return tid, slot, {"mode": "simulated", "target_ms": spec.estimated_ms}, None
        except Exception as exc:  # noqa: BLE001 - captured into state machine
            return tid, slot, None, str(exc)

    async def _cascade_skip_downstream(self, failed_tid: str, run_start: float) -> None:
        """Immediately mark all direct and transitive downstream PENDING nodes as SKIPPED."""
        failed_name = self.task_map[failed_tid].name
        queue: deque[str] = deque(sorted(self.dependents.get(failed_tid, [])))
        visited: set[str] = set()

        while queue:
            downstream_id = queue.popleft()
            if downstream_id in visited:
                continue
            visited.add(downstream_id)

            state = self.nodes[downstream_id]
            if state.status == TaskStatus.PENDING:
                now_ms = self._elapsed_ms(run_start)
                state.status = TaskStatus.SKIPPED
                state.actual_ms = 0
                state.started_offset_ms = now_ms
                state.ended_offset_ms = now_ms
                state.skip_reason = f"上游节点 {failed_tid}（{failed_name}）执行失败，触发熔断跳过"

                await self._emit(
                    {
                        "type": "node_skipped",
                        "run_id": self.run_id,
                        "task_id": downstream_id,
                        "offset_ms": now_ms,
                        "node": state.to_dict(),
                        "message": f"[{downstream_id}] {state.name} 已熔断跳过（因 {failed_tid} 失败）",
                    }
                )

            for child in sorted(self.dependents.get(downstream_id, [])):
                if child not in visited:
                    queue.append(child)

    def _compute_run_status(self) -> RunStatus:
        """Derive overall run status from terminal node statuses."""
        statuses = {node.status for node in self.nodes.values()}
        if TaskStatus.FAILED in statuses:
            return (
                RunStatus.PARTIAL_FAILED
                if TaskStatus.SUCCESS in statuses
                else RunStatus.FAILED
            )
        return RunStatus.SUCCESS

    async def _emit(self, payload: dict[str, Any]) -> None:
        if self.on_event is not None:
            await self.on_event(payload)

    @staticmethod
    def _elapsed_ms(start_perf: float) -> int:
        return max(0, int(round((time.perf_counter() - start_perf) * 1000)))
