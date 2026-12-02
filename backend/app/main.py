"""FastAPI application factory and lifecycle entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.services import RiskScanner, RunEventBus, WorkbenchService
from app.storage import Database, WorkbenchRepository

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "finbatch.db"
FRONTEND_DIST_PATH = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(db_path: str | Path | None = None) -> FastAPI:
    """Create and configure the FinBatch Workbench FastAPI application."""
    resolved_db = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    database = Database(resolved_db)
    repository = WorkbenchRepository(database)
    risk_scanner = RiskScanner(repository)
    event_bus = RunEventBus()
    service = WorkbenchService(
        repository=repository,
        risk_scanner=risk_scanner,
        event_bus=event_bus,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.workbench_service.initialize_on_startup(default_tx_count=3000)
        yield

    app = FastAPI(
        title="FinBatch Workbench API",
        description="金融日终风控调度工作台后端接口（DAG 评估、并发执行与风控规则扫描）",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.workbench_service = service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    # Optionally serve built frontend assets when frontend/dist exists
    if FRONTEND_DIST_PATH.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST_PATH, html=True), name="frontend")

    return app


app = create_app()
