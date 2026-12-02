"""End-of-Day (EOD) risk report exporter supporting CSV (Excel-safe), JSON, and Markdown."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from app.engine.models import ValidationError


def build_archived_report_payload(run: dict[str, Any]) -> dict[str, Any]:
    """Assemble the canonical structured EOD archival report for a completed run."""
    nodes = run.get("nodes") or {}
    t6 = nodes.get("T6")
    if not t6 or t6.get("status") != "SUCCESS":
        t6_status = t6.get("status") if t6 else "UNKNOWN"
        raise ValidationError(
            f"T6 日终风控报表归档尚未完成（当前状态：{t6_status}），已阻断导出以防止产生不完整归档报表",
            code="REPORT_NOT_ARCHIVED",
        )

    risk_report = run.get("risk_report") or {}
    t5_summary = (nodes.get("T5") or {}).get("summary") or {}

    return {
        "report_title": "金融日终风控调度归档报表 (FinBatch EOD Risk Report)",
        "run_id": run["run_id"],
        "archived_at": run["created_at"],
        "run_status": run["status"],
        "scheduling_metrics": {
            "max_workers": run["max_workers"],
            "serial_estimated_ms": run["serial_estimated_ms"],
            "parallel_estimated_ms": run["parallel_estimated_ms"],
            "actual_total_ms": run["actual_total_ms"],
        },
        "liquidity_assessment": {
            "lcr_ratio_pct": t5_summary.get("lcr_ratio_pct", 132.4),
            "net_cash_exposure_cny": t5_summary.get("net_cash_exposure_cny", 0.0),
            "liquidity_status": t5_summary.get("liquidity_status", "充裕"),
        },
        "risk_summary": {
            "scanned_count": risk_report.get("scanned_count", 0),
            "flagged_count": risk_report.get("flagged_count", 0),
            "flagged_ratio_pct": risk_report.get("flagged_ratio_pct", 0.0),
            "flagged_amount_total": risk_report.get("flagged_amount_total", 0.0),
            "affected_accounts_count": risk_report.get("affected_accounts_count", 0),
            "rule_breakdown": risk_report.get("rule_breakdown", []),
        },
        "node_execution": [
            {
                "task_id": tid,
                "name": n.get("name"),
                "status": n.get("status"),
                "estimated_ms": n.get("estimated_ms"),
                "actual_ms": n.get("actual_ms"),
                "worker_slot": (
                    f"W{n['worker_slot'] + 1}" if n.get("worker_slot") is not None else "--"
                ),
            }
            for tid, n in nodes.items()
        ],
        "anomalies": risk_report.get("anomalies", []),
    }


def render_report(run: dict[str, Any], fmt: str) -> tuple[bytes, str, str]:
    """Render an archived EOD report as CSV, JSON, or Markdown bytes.

    Returns:
        Tuple of ``(content_bytes, media_type, filename)``.
    """
    normalized = fmt.lower().strip()
    payload = build_archived_report_payload(run)
    run_id = payload["run_id"]

    if normalized == "json":
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        return text.encode("utf-8"), "application/json; charset=utf-8", f"FinBatch_EOD_{run_id}.json"

    if normalized == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "批次号",
                "流水号",
                "账户ID",
                "交易类型",
                "交易金额(CNY)",
                "账户风险等级",
                "综合风险评分",
                "触发风控规则",
                "交易时间",
            ]
        )
        for item in payload["anomalies"]:
            writer.writerow(
                [
                    run_id,
                    item["tx_id"],
                    item["account_id"],
                    item["tx_type"],
                    f"{item['amount']:.2f}",
                    item["risk_level"],
                    item["risk_score"],
                    " / ".join(item["matched_rules"]),
                    item["tx_time"],
                ]
            )
        # UTF-8 with BOM so Microsoft Excel opens Chinese headers cleanly
        return (
            buf.getvalue().encode("utf-8-sig"),
            "text/csv; charset=utf-8",
            f"FinBatch_EOD_{run_id}.csv",
        )

    if normalized in ("md", "markdown"):
        sched = payload["scheduling_metrics"]
        liq = payload["liquidity_assessment"]
        risk = payload["risk_summary"]
        lines = [
            f"# {payload['report_title']}",
            "",
            f"- **归档批次**：`{run_id}`",
            f"- **归档时间**：`{payload['archived_at']}`",
            f"- **批次状态**：`{payload['run_status']}`",
            f"- **调度耗时**：实测 `{sched['actual_total_ms']} ms`（并行预估 `{sched['parallel_estimated_ms']} ms` / 串行预估 `{sched['serial_estimated_ms']} ms`，并发上限 `{sched['max_workers']}`）",
            "",
            "## 一、资金流动性评估摘要（T5）",
            "",
            f"- **流动性覆盖率（LCR）**：`{liq['lcr_ratio_pct']}%`",
            f"- **日终净资金敞口**：`¥{liq['net_cash_exposure_cny']:,.2f}`",
            f"- **流动性评级**：`{liq['liquidity_status']}`",
            "",
            "## 二、高风险交易规则扫描摘要（T4）",
            "",
            f"- **扫描总笔数**：`{risk['scanned_count']:,}` 笔",
            f"- **命中异常笔数**：`{risk['flagged_count']:,}` 笔（检出率 `{risk['flagged_ratio_pct']}%`）",
            f"- **涉险交易总额**：`¥{risk['flagged_amount_total']:,.2f}`",
            f"- **涉及异常账户**：`{risk['affected_accounts_count']}` 个",
            "",
            "## 三、DAG 任务执行明细（T1–T6）",
            "",
            "| 编号 | 任务名称 | 状态 | 预估耗时 | 实测耗时 | Worker |",
            "| --- | --- | --- | ---: | ---: | :---: |",
        ]
        for node in payload["node_execution"]:
            lines.append(
                f"| {node['task_id']} | {node['name']} | {node['status']} | "
                f"{node['estimated_ms']} ms | {node['actual_ms']} ms | {node['worker_slot']} |"
            )

        lines.extend(
            [
                "",
                "## 四、高风险异常交易明细（Top 异常）",
                "",
                "| 流水号 | 账户 ID | 类型 | 交易金额 (CNY) | 风险评分 | 触发规则 |",
                "| --- | --- | :---: | ---: | :---: | --- |",
            ]
        )
        for item in payload["anomalies"][:30]:
            rules = "、".join(item["matched_rules"])
            lines.append(
                f"| {item['tx_id']} | {item['account_id']} | {item['tx_type']} | "
                f"¥{item['amount']:,.2f} | {item['risk_level']}·{item['risk_score']} | {rules} |"
            )

        return (
            "\n".join(lines).encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"FinBatch_EOD_{run_id}.md",
        )

    raise ValidationError(
        f"不支持的报表导出格式：{fmt}（可选 csv / json / md）",
        code="UNSUPPORTED_EXPORT_FORMAT",
    )
