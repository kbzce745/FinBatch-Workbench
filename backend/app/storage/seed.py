"""Seed definitions for the 6 FinBatch DAG tasks and simulated financial transactions."""

from __future__ import annotations

import random
from typing import Any

DEFAULT_TASKS: list[dict[str, Any]] = [
    {
        "id": "T1",
        "sort_order": 1,
        "name": "行情数据同步",
        "description": "模拟拉取收盘行情基准数据",
        "estimated_ms": 800,
        "is_dynamic": False,
        "dependencies": [],
    },
    {
        "id": "T2",
        "sort_order": 2,
        "name": "交易流水清洗",
        "description": "模拟对日终原始流水进行格式校验与去重",
        "estimated_ms": 1200,
        "is_dynamic": False,
        "dependencies": ["T1"],
    },
    {
        "id": "T3",
        "sort_order": 3,
        "name": "账户持仓核算",
        "description": "模拟计算各账户最新资产与持仓分布",
        "estimated_ms": 1500,
        "is_dynamic": False,
        "dependencies": ["T1"],
    },
    {
        "id": "T4",
        "sort_order": 4,
        "name": "高风险交易规则扫描",
        "description": "真实读取模拟流水数据，筛选高风险异常交易并生成统计摘要",
        "estimated_ms": 650,
        "is_dynamic": True,
        "dependencies": ["T2", "T3"],
    },
    {
        "id": "T5",
        "sort_order": 5,
        "name": "资金流动性评估",
        "description": "模拟评估整体资金敞口与流动性指标",
        "estimated_ms": 1000,
        "is_dynamic": False,
        "dependencies": ["T3"],
    },
    {
        "id": "T6",
        "sort_order": 6,
        "name": "日终风控报表归档",
        "description": "模拟汇总风控扫描与流动性评估结果并归档",
        "estimated_ms": 600,
        "is_dynamic": False,
        "dependencies": ["T4", "T5"],
    },
]


def generate_transactions(count: int = 3000, seed: int | None = None) -> list[dict[str, Any]]:
    """Generate realistic end-of-day financial transactions with controllable risk clusters.

    Args:
        count: Number of transaction records to generate (clamped to 1,000–5,000).
        seed: Optional random seed for deterministic generation.

    Returns:
        List of transaction dictionaries ready for batch insertion.
    """
    clamped = max(1000, min(5000, int(count)))
    rng = random.Random(seed if seed is not None else 20261202 + clamped)

    # Build a pool of 180 accounts with persistent risk profiles
    accounts: list[tuple[str, str]] = []
    for idx in range(1, 181):
        acc_id = f"ACC-{1000 + idx}"
        roll = rng.random()
        if roll < 0.68:
            risk = "低"
        elif roll < 0.89:
            risk = "中"
        else:
            risk = "高"
        accounts.append((acc_id, risk))

    # Designate 6 accounts for suspicious high-frequency split-transfer bursts
    burst_accounts = [acc for acc, risk in accounts if risk in ("中", "高")][:6]
    tx_types = ["买入", "卖出", "转账"]
    tx_type_weights = [0.44, 0.34, 0.22]

    records: list[dict[str, Any]] = []
    burst_quota = min(72, clamped // 35)

    for i in range(1, clamped + 1):
        tx_id = f"TX20261202{i:06d}"

        if i <= burst_quota and burst_accounts:
            # Concentrated high-frequency split transactions (triggers burst risk rule)
            acc_id = burst_accounts[(i - 1) % len(burst_accounts)]
            risk_level = next(r for a, r in accounts if a == acc_id)
            tx_type = "转账" if i % 3 != 0 else "买入"
            amount = round(rng.uniform(180_000, 480_000), 2)
        else:
            acc_id, risk_level = rng.choice(accounts)
            tx_type = rng.choices(tx_types, weights=tx_type_weights, k=1)[0]

            # Heavy-tailed realistic trade sizes in CNY
            tier = rng.random()
            if tier < 0.72:
                amount = round(rng.uniform(2_000, 95_000), 2)
            elif tier < 0.94:
                amount = round(rng.uniform(95_000, 480_000), 2)
            elif tier < 0.985:
                amount = round(rng.uniform(480_000, 1_150_000), 2)
            else:
                amount = round(rng.uniform(1_150_000, 2_850_000), 2)

            # High-risk accounts occasionally initiate elevated-value trades
            if risk_level == "高" and rng.random() < 0.16:
                amount = round(rng.uniform(520_000, 1_950_000), 2)

        # Trading session timestamps 09:30:00 – 15:00:00
        trading_seconds = rng.randint(0, 5 * 3600 + 1800)
        total_sec = 9 * 3600 + 30 * 60 + trading_seconds
        hour = total_sec // 3600
        minute = (total_sec % 3600) // 60
        second = total_sec % 60
        tx_time = f"2026-12-02 {hour:02d}:{minute:02d}:{second:02d}"

        records.append(
            {
                "tx_id": tx_id,
                "account_id": acc_id,
                "tx_type": tx_type,
                "amount": amount,
                "risk_level": risk_level,
                "tx_time": tx_time,
            }
        )

    return records
