"""Real T4 high-risk financial transaction rule scanning engine."""

from __future__ import annotations

import asyncio
import math
import time
from collections import defaultdict
from typing import Any

from app.storage.repository import WorkbenchRepository

CHUNK_SIZE = 500
CHUNK_IO_DELAY_SEC = 0.075  # Simulates realistic chunked rule-engine I/O & audit scoring


class RiskScanner:
    """Scans SQLite transaction records against institutional EOD risk rules."""

    def __init__(self, repository: WorkbenchRepository) -> None:
        self.repository = repository

    def estimate_duration_ms(self, tx_count: int) -> tuple[int, str]:
        """Dynamically estimate T4 duration based on data volume and recent calibration."""
        chunks = max(1, math.ceil(tx_count / CHUNK_SIZE))
        model_estimate = 90 + chunks * int(CHUNK_IO_DELAY_SEC * 1000) + int(tx_count * 0.015)

        latest_actual = self.repository.get_latest_t4_actual_ms()
        if latest_actual is not None and abs(latest_actual - model_estimate) <= max(250, model_estimate * 0.5):
            calibrated = int(round(model_estimate * 0.6 + latest_actual * 0.4))
            note = f"动态估算：基于 {tx_count:,} 笔流水与历史实测 ({latest_actual} ms) 校准"
            return calibrated, note

        note = f"动态估算：基于当前 {tx_count:,} 笔流水（{chunks} 个扫描分片）动态测算"
        return model_estimate, note

    async def scan_transactions(self) -> dict[str, Any]:
        """Load transactions from SQLite and evaluate all EOD risk rules asynchronously."""
        started = time.perf_counter()
        transactions = await asyncio.to_thread(self.repository.fetch_all_transactions)
        total_scanned = len(transactions)

        # Pass 1: Aggregate account-level transfer velocity for split-transfer AML rule
        transfer_counts: dict[str, int] = defaultdict(int)
        transfer_totals: dict[str, float] = defaultdict(float)
        for tx in transactions:
            if tx["tx_type"] == "转账":
                acc = tx["account_id"]
                transfer_counts[acc] += 1
                transfer_totals[acc] += float(tx["amount"])

        burst_accounts = {
            acc
            for acc, cnt in transfer_counts.items()
            if cnt >= 8 and transfer_totals[acc] >= 2_500_000.0
        }

        # Pass 2: Chunked rule evaluation (yields to event loop so parallel tasks run smoothly)
        flagged: list[dict[str, Any]] = []
        rule_counts: dict[str, int] = {
            "高风险账户大额异动": 0,
            "异常巨额转账": 0,
            "高频拆分疑似洗钱": 0,
        }
        risk_level_hits: dict[str, int] = {"高": 0, "中": 0, "低": 0}
        affected_accounts: set[str] = set()
        flagged_amount_total = 0.0

        for start_idx in range(0, total_scanned, CHUNK_SIZE):
            chunk = transactions[start_idx : start_idx + CHUNK_SIZE]
            for tx in chunk:
                amount = float(tx["amount"])
                risk_level = tx["risk_level"]
                tx_type = tx["tx_type"]
                acc = tx["account_id"]

                matched_rules: list[str] = []
                score = 0

                if risk_level == "高" and amount >= 500_000.0:
                    matched_rules.append("高风险账户大额异动")
                    rule_counts["高风险账户大额异动"] += 1
                    score += 55 if amount >= 1_000_000.0 else 42

                if tx_type == "转账" and amount >= 1_000_000.0:
                    matched_rules.append("异常巨额转账")
                    rule_counts["异常巨额转账"] += 1
                    score += 45

                if acc in burst_accounts and tx_type == "转账" and amount >= 180_000.0:
                    matched_rules.append("高频拆分疑似洗钱")
                    rule_counts["高频拆分疑似洗钱"] += 1
                    score += 36

                if matched_rules:
                    risk_score = min(99, score + (10 if len(matched_rules) > 1 else 0))
                    risk_level_hits[risk_level] = risk_level_hits.get(risk_level, 0) + 1
                    affected_accounts.add(acc)
                    flagged_amount_total += amount
                    flagged.append(
                        {
                            "tx_id": tx["tx_id"],
                            "account_id": acc,
                            "tx_type": tx_type,
                            "amount": round(amount, 2),
                            "risk_level": risk_level,
                            "tx_time": tx["tx_time"],
                            "matched_rules": matched_rules,
                            "risk_score": risk_score,
                        }
                    )

            # Realistic chunked scoring yield (allows concurrent T5 execution to progress)
            await asyncio.sleep(CHUNK_IO_DELAY_SEC)

        flagged.sort(key=lambda item: (-item["risk_score"], -item["amount"], item["tx_id"]))
        scan_elapsed_ms = max(1, int(round((time.perf_counter() - started) * 1000)))
        flagged_count = len(flagged)
        flagged_ratio = round((flagged_count / total_scanned) * 100, 2) if total_scanned else 0.0

        risk_report = {
            "scanned_count": total_scanned,
            "flagged_count": flagged_count,
            "flagged_ratio_pct": flagged_ratio,
            "flagged_amount_total": round(flagged_amount_total, 2),
            "affected_accounts_count": len(affected_accounts),
            "scan_elapsed_ms": scan_elapsed_ms,
            "rule_breakdown": [
                {"rule": rule, "count": count} for rule, count in rule_counts.items()
            ],
            "risk_level_hits": risk_level_hits,
            "anomalies": flagged[:60],
        }

        return {
            "mode": "real_risk_scan",
            "scanned_count": total_scanned,
            "flagged_count": flagged_count,
            "flagged_amount_total": round(flagged_amount_total, 2),
            "risk_report": risk_report,
        }
