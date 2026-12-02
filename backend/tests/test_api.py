"""API integration tests covering initialization, dry-run, cycle errors, and real T4 scan."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def test_full_api_lifecycle_and_t4_real_scan(tmp_path: Path) -> None:
    db_file = tmp_path / "test_finbatch.db"
    app = create_app(db_path=db_file)

    with TestClient(app) as client:
        # 1. Startup auto-initializes 3000 transactions & 6 tasks
        tasks_resp = client.get("/api/tasks")
        assert tasks_resp.status_code == 200
        body = tasks_resp.json()
        assert len(body["tasks"]) == 6
        assert body["stats"]["total_count"] == 3000
        t4 = next(t for t in body["tasks"] if t["id"] == "T4")
        assert t4["is_dynamic"] is True
        assert t4["estimated_ms"] > 0

        # 2. Dry-run succeeds and compares serial vs parallel
        dry_resp = client.post("/api/dry-run", json={"max_workers": 2})
        assert dry_resp.status_code == 200
        plan = dry_resp.json()
        assert plan["parallel_total_ms"] < plan["serial_total_ms"]
        assert plan["speedup_ratio"] > 1.0
        assert len(plan["schedule"]) == 6

        # 3. Cycle detection returns HTTP 422 with exact cycle_path
        cyclic_tasks = [
            {"id": t["id"], "estimated_ms": t["estimated_ms"], "dependencies": list(t["dependencies"])}
            for t in body["tasks"]
        ]
        cyclic_tasks[0]["dependencies"] = ["T6"]  # T1 depends on T6 -> cycle
        cyc_resp = client.post("/api/dry-run", json={"max_workers": 2, "tasks": cyclic_tasks})
        assert cyc_resp.status_code == 422
        detail = cyc_resp.json()["detail"]
        assert detail["code"] == "CYCLE_DETECTED"
        assert "T1" in detail["cycle_path"] and "T6" in detail["cycle_path"]

        # 4. Run real execution with fast mocked durations for non-T4 tasks (T4 still scans real DB!)
        fast_tasks = [
            {"id": t["id"], "estimated_ms": 30 if t["id"] != "T4" else t["estimated_ms"], "dependencies": t["dependencies"]}
            for t in body["tasks"]
        ]
        run_resp = client.post("/api/runs", json={"max_workers": 3, "tasks": fast_tasks})
        assert run_resp.status_code == 200
        run_id = run_resp.json()["run_id"]

        # Poll until completion
        final_run = None
        for _ in range(40):
            snap = client.get(f"/api/runs/{run_id}").json()
            if snap["status"] in ("SUCCESS", "PARTIAL_FAILED", "FAILED"):
                final_run = snap
                break
            time.sleep(0.1)

        assert final_run is not None
        assert final_run["status"] == "SUCCESS"
        assert all(node["status"] == "SUCCESS" for node in final_run["nodes"].values())
        report = final_run["risk_report"]
        assert report is not None
        assert report["scanned_count"] == 3000
        assert report["flagged_count"] > 0
        assert len(report["anomalies"]) > 0
