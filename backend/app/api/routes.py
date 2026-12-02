"""RESTful API and SSE endpoints for FinBatch Workbench."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse

from app.engine import CycleDetectedError, ValidationError
from app.services.report_exporter import render_report
from app.services.workbench import WorkbenchService

from .schemas import (
    CsvImportRequest,
    DryRunRequest,
    DryRunResponse,
    InitRequest,
    StartRunRequest,
    TasksUpdateRequest,
    TaskScheduleResponse,
)

router = APIRouter(prefix="/api", tags=["FinBatch Workbench"])


def get_service(request: Request) -> WorkbenchService:
    """Resolve the shared WorkbenchService instance from app state."""
    return request.app.state.workbench_service


def _raise_validation_http_error(exc: ValidationError) -> None:
    if isinstance(exc, CycleDetectedError):
        raise HTTPException(
            status_code=422,
            detail={
                "code": exc.code,
                "message": exc.message,
                "cycle_path": exc.cycle_path,
            },
        ) from exc
    raise HTTPException(
        status_code=422,
        detail={
            "code": exc.code,
            "message": exc.message,
        },
    ) from exc


@router.get("/health")
def health_check() -> dict[str, str]:
    """Liveness probe endpoint."""
    return {"status": "ok"}


@router.get("/overview")
def get_overview(service: WorkbenchService = Depends(get_service)) -> dict[str, Any]:
    """Return transaction pool statistics and latest risk summary."""
    return service.get_overview()


@router.post("/init")
def init_workbench_data(
    payload: InitRequest | None = None,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Reset and regenerate simulated financial transactions and default tasks."""
    req = payload or InitRequest()
    return service.reset_data(tx_count=req.tx_count)


@router.post("/transactions/import")
def import_transactions_csv(
    payload: CsvImportRequest,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Import transaction records from a PaySim or standard FinBatch CSV file."""
    try:
        return service.import_transactions_csv(
            csv_text=payload.csv_text,
            filename=payload.filename,
        )
    except ValidationError as exc:
        _raise_validation_http_error(exc)


@router.post("/transactions/load-public-sample")
def load_public_paysim_sample(
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Load the bundled Hugging Face PaySim public financial fraud CSV dataset sample."""
    try:
        return service.load_public_paysim_sample()
    except ValidationError as exc:
        _raise_validation_http_error(exc)


@router.get("/tasks")
def list_tasks(service: WorkbenchService = Depends(get_service)) -> dict[str, Any]:
    """Fetch the current DAG task definitions including dynamic T4 estimation."""
    return {
        "tasks": service.get_tasks_with_dynamic_estimates(),
        "stats": service.repository.get_transaction_stats(),
    }


@router.put("/tasks")
def update_tasks(
    payload: TasksUpdateRequest,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Persist user adjustments to task durations and dependencies."""
    raw = [item.model_dump() for item in payload.tasks]
    updated = service.update_tasks(raw)
    return {"tasks": updated}


@router.post("/tasks/reset")
def reset_tasks(service: WorkbenchService = Depends(get_service)) -> dict[str, Any]:
    """Restore the 6 preset FinBatch DAG tasks to default durations and dependencies."""
    return {"tasks": service.reset_tasks()}


@router.post("/dry-run", response_model=DryRunResponse)
def evaluate_dry_run(
    payload: DryRunRequest,
    service: WorkbenchService = Depends(get_service),
) -> DryRunResponse:
    """Validate DAG for cycles and compute serial/parallel timing and critical path."""
    overrides = [t.model_dump() for t in payload.tasks] if payload.tasks is not None else None
    try:
        plan = service.evaluate_dry_run(
            max_workers=payload.max_workers,
            task_overrides=overrides,
        )
    except ValidationError as exc:
        _raise_validation_http_error(exc)

    return DryRunResponse(
        max_workers=plan.max_workers,
        serial_total_ms=plan.serial_total_ms,
        parallel_total_ms=plan.parallel_total_ms,
        theoretical_min_ms=plan.theoretical_min_ms,
        time_saved_ms=plan.time_saved_ms,
        speedup_ratio=plan.speedup_ratio,
        critical_path=plan.critical_path,
        cpm_critical_path=plan.cpm_critical_path,
        topo_order=plan.topo_order,
        schedule=[TaskScheduleResponse(**asdict(item)) for item in plan.schedule],
        meta={"tx_count": service.repository.get_transaction_stats()["total_count"]},
    )


@router.post("/runs")
async def start_run(
    payload: StartRunRequest,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Launch an asynchronous DAG execution run and return the initial run snapshot."""
    overrides = [t.model_dump() for t in payload.tasks] if payload.tasks is not None else None
    fail_node = payload.fail_node_id or None
    try:
        snapshot = await service.start_execution(
            max_workers=payload.max_workers,
            fail_node_id=fail_node,
            task_overrides=overrides,
        )
    except ValidationError as exc:
        _raise_validation_http_error(exc)
    return snapshot


@router.get("/runs")
def list_runs(
    limit: int = 12,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Return recent execution runs."""
    return {"runs": service.list_runs(limit=max(1, min(50, limit)))}


@router.get("/runs/{run_id}")
def get_run(
    run_id: str,
    service: WorkbenchService = Depends(get_service),
) -> dict[str, Any]:
    """Return the latest snapshot of a specific execution run."""
    record = service.get_run(run_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RUN_NOT_FOUND", "message": f"未找到执行记录：{run_id}"},
        )
    return record


@router.get("/runs/{run_id}/report")
def export_archived_report(
    run_id: str,
    format: str = Query(default="csv", description="导出格式：csv / json / md"),
    service: WorkbenchService = Depends(get_service),
) -> Response:
    """Export the T6 archived EOD risk report when T6 has completed successfully."""
    record = service.get_run(run_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RUN_NOT_FOUND", "message": f"未找到执行记录：{run_id}"},
        )
    try:
        content, media_type, filename = render_report(record, fmt=format)
    except ValidationError as exc:
        status_code = 409 if exc.code == "REPORT_NOT_ARCHIVED" else 422
        raise HTTPException(
            status_code=status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    service: WorkbenchService = Depends(get_service),
) -> StreamingResponse:
    """Stream real-time node state transitions via Server-Sent Events (SSE)."""
    if service.get_run(run_id) is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RUN_NOT_FOUND", "message": f"未找到执行记录：{run_id}"},
        )

    async def event_generator() -> AsyncIterator[str]:
        async for event in service.event_bus.subscribe(run_id):
            event_type = event.get("type", "message")
            data_str = json.dumps(event, ensure_ascii=False)
            yield f"event: {event_type}\ndata: {data_str}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
