"""Tests for CSV importing (PaySim HF dataset + standard CSV), SSE event bus, and full REST routes."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.models import ValidationError
from app.main import create_app
from app.services.event_bus import RunEventBus
from app.storage.csv_importer import parse_transactions_csv


def test_event_bus_live_streaming_and_late_replay() -> None:
    async def scenario() -> None:
        bus = RunEventBus()
        received_live: list[dict] = []

        async def consumer() -> None:
            async for ev in bus.subscribe("RUN-1"):
                received_live.append(ev)

        task = asyncio.create_task(consumer())
        await asyncio.sleep(0.01)
        await bus.publish("RUN-1", {"type": "node_started", "task_id": "T1"})
        await bus.publish("RUN-1", {"type": "run_completed", "status": "SUCCESS"})
        await bus.close("RUN-1")
        await task

        assert len(received_live) == 2
        assert received_live[0]["task_id"] == "T1"

        # Late subscriber after close still replays full event history
        replayed = [ev async for ev in bus.subscribe("RUN-1")]
        assert replayed == received_live

    asyncio.run(scenario())


def test_csv_parser_handles_standard_and_error_cases() -> None:
    chinese_csv = (
        "流水号,账户ID,交易类型,交易金额,账户风险等级,交易时间\n"
        "TX001,ACC-01,转账,1250000.00,高,2026-12-02 10:15:00\n"
        "TX002,ACC-02,买入,35000.50,低,2026-12-02 11:00:00\n"
    )
    records, fmt = parse_transactions_csv(chinese_csv)
    assert fmt == "standard"
    assert len(records) == 2
    assert records[0]["amount"] == 1250000.0
    assert records[0]["risk_level"] == "高"

    with pytest.raises(ValidationError) as empty_err:
        parse_transactions_csv("   ")
    assert empty_err.value.code == "EMPTY_CSV"

    with pytest.raises(ValidationError) as bad_header_err:
        parse_transactions_csv("foo,bar\n1,2\n")
    assert bad_header_err.value.code == "UNSUPPORTED_CSV_SCHEMA"


def test_api_routes_csv_paysim_import_and_sse_stream(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "full_routes.db")
    with TestClient(app) as client:
        # Health & overview
        assert client.get("/api/health").json() == {"status": "ok"}
        overview = client.get("/api/overview").json()
        assert overview["stats"]["total_count"] == 3000

        # Re-init with 1,500 rows
        init_res = client.post("/api/init", json={"tx_count": 1500})
        assert init_res.status_code == 200
        assert init_res.json()["transaction_count"] == 1500

        # Load real bundled Hugging Face PaySim CSV sample (2,000 rows)
        sample_res = client.post("/api/transactions/load-public-sample")
        assert sample_res.status_code == 200
        sample_body = sample_res.json()
        assert sample_body["imported_count"] == 2000
        assert sample_body["detected_format"] == "paysim"
        assert "PaySim" in sample_body["stats"]["data_source"]

        # Upload custom standard CSV via /api/transactions/import
        custom_csv = (
            "account_id,tx_type,amount,risk_level\n"
            "ACC-9001,TRANSFER,1500000,HIGH\n"
            "ACC-9002,BUY,25000,LOW\n"
        )
        imp_res = client.post(
            "/api/transactions/import",
            json={"filename": "custom_test.csv", "csv_text": custom_csv},
        )
        assert imp_res.status_code == 200
        assert imp_res.json()["imported_count"] == 2

        # Invalid CSV returns HTTP 422
        bad_imp = client.post(
            "/api/transactions/import",
            json={"filename": "bad.csv", "csv_text": "colA,colB\n1,2\n"},
        )
        assert bad_imp.status_code == 422

        # Reload PaySim 2,000 rows, update tasks, reset tasks
        assert client.post("/api/transactions/load-public-sample").status_code == 200
        tasks = client.get("/api/tasks").json()["tasks"]
        tasks[0]["estimated_ms"] = 45
        put_res = client.put("/api/tasks", json={"tasks": tasks})
        assert put_res.status_code == 200
        assert put_res.json()["tasks"][0]["estimated_ms"] == 45

        reset_res = client.post("/api/tasks/reset")
        assert reset_res.status_code == 200
        assert reset_res.json()["tasks"][0]["estimated_ms"] == 800

        # Run fast execution over the 2,000-row PaySim dataset and read SSE stream + history
        fast_tasks = [
            {
                "id": t["id"],
                "estimated_ms": 20 if t["id"] != "T4" else t["estimated_ms"],
                "dependencies": t["dependencies"],
            }
            for t in reset_res.json()["tasks"]
        ]
        run_res = client.post("/api/runs", json={"max_workers": 2, "tasks": fast_tasks})
        assert run_res.status_code == 200
        run_id = run_res.json()["run_id"]

        # Stream SSE events until stream ends
        with client.stream("GET", f"/api/runs/{run_id}/events") as sse_resp:
            assert sse_resp.status_code == 200
            raw_stream = "".join(sse_resp.iter_text())
        assert "event: run_started" in raw_stream
        assert "event: run_completed" in raw_stream

        # Verify T4 actually scanned the 2,000 real PaySim rows and flagged high-risk items
        final_run = client.get(f"/api/runs/{run_id}").json()
        assert final_run["status"] == "SUCCESS"
        assert final_run["risk_report"]["scanned_count"] == 2000
        assert final_run["risk_report"]["flagged_count"] > 0

        # Verify T6 EOD archival report export in CSV, JSON, and Markdown formats
        csv_export = client.get(f"/api/runs/{run_id}/report?format=csv")
        assert csv_export.status_code == 200
        assert "attachment;" in csv_export.headers["content-disposition"]
        assert "批次号" in csv_export.content.decode("utf-8-sig")

        json_export = client.get(f"/api/runs/{run_id}/report?format=json")
        assert json_export.status_code == 200
        jdata = json_export.json()
        assert jdata["run_id"] == run_id
        assert jdata["liquidity_assessment"]["lcr_ratio_pct"] > 100
        assert jdata["risk_summary"]["scanned_count"] == 2000

        md_export = client.get(f"/api/runs/{run_id}/report?format=md")
        assert md_export.status_code == 200
        assert "# 金融日终风控调度归档报表" in md_export.text

        # Unsupported export format returns 422
        assert client.get(f"/api/runs/{run_id}/report?format=xml").status_code == 422

        # When T2 fails and T6 is SKIPPED, exporting report must be blocked with HTTP 409
        fail_run_res = client.post(
            "/api/runs",
            json={"max_workers": 2, "fail_node_id": "T2", "tasks": fast_tasks},
        )
        fail_run_id = fail_run_res.json()["run_id"]
        with client.stream("GET", f"/api/runs/{fail_run_id}/events") as sse_fail:
            _ = "".join(sse_fail.iter_text())
        blocked_export = client.get(f"/api/runs/{fail_run_id}/report?format=csv")
        assert blocked_export.status_code == 409
        assert blocked_export.json()["detail"]["code"] == "REPORT_NOT_ARCHIVED"

        # Run history & 404 checks
        runs_list = client.get("/api/runs").json()["runs"]
        assert any(r["run_id"] == run_id for r in runs_list)
        assert client.get("/api/runs/NON-EXISTENT").status_code == 404
        assert client.get("/api/runs/NON-EXISTENT/events").status_code == 404
        assert client.get("/api/runs/NON-EXISTENT/report").status_code == 404

        # Wait briefly to make sure async cleanup finishes cleanly
        time.sleep(0.05)
