"""CSV parser and schema adapter supporting both PaySim (Hugging Face) and standard CSVs."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.engine.models import ValidationError

MAX_IMPORT_ROWS = 5000

PAYSIM_TYPE_MAP: dict[str, str] = {
    "TRANSFER": "转账",
    "CASH_OUT": "转账",
    "CASH_IN": "买入",
    "PAYMENT": "卖出",
    "DEBIT": "卖出",
}

STANDARD_TYPE_MAP: dict[str, str] = {
    "买入": "买入",
    "卖出": "卖出",
    "转账": "转账",
    "BUY": "买入",
    "SELL": "卖出",
    "TRANSFER": "转账",
}

STANDARD_RISK_MAP: dict[str, str] = {
    "高": "高",
    "中": "中",
    "低": "低",
    "HIGH": "高",
    "MEDIUM": "中",
    "LOW": "低",
}


def parse_transactions_csv(
    csv_text: str,
    max_rows: int = MAX_IMPORT_ROWS,
) -> tuple[list[dict[str, Any]], str]:
    """Parse raw CSV text into normalized FinBatch transaction records.

    Automatically detects either:
    1. PaySim public fraud dataset schema (``type``, ``amount``, ``nameOrig``, ``isFraud``, ...).
    2. Standard FinBatch CSV schema (``tx_id/流水号``, ``account_id/账户ID``, ``tx_type/交易类型``,
       ``amount/交易金额``, ``risk_level/风险等级``).

    Returns:
        Tuple of ``(records, detected_format)``.

    Raises:
        ValidationError: If CSV is empty or missing required columns.
    """
    cleaned = csv_text.lstrip("\ufeff").strip()
    if not cleaned:
        raise ValidationError("上传的 CSV 内容为空", code="EMPTY_CSV")

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValidationError("无法解析 CSV 表头", code="INVALID_CSV_HEADER")

    headers = {h.strip() for h in reader.fieldnames if h}
    is_paysim = {"type", "amount", "nameOrig"}.issubset(headers)

    if is_paysim:
        records = _parse_paysim_rows(reader, max_rows=max_rows)
        fmt = "paysim"
    else:
        records = _parse_standard_rows(reader, headers, max_rows=max_rows)
        fmt = "standard"

    if not records:
        raise ValidationError("CSV 中未解析出有效的交易流水记录", code="NO_VALID_ROWS")

    return records, fmt


def _parse_paysim_rows(
    reader: csv.DictReader[str],
    max_rows: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for idx, row in enumerate(reader, start=1):
        if len(records) >= max_rows:
            break
        raw_type = (row.get("type") or "").strip().upper()
        account_id = (row.get("nameOrig") or "").strip()
        try:
            amount = round(float(row.get("amount") or 0), 2)
        except ValueError:
            continue
        if not account_id or amount <= 0:
            continue

        tx_type = PAYSIM_TYPE_MAP.get(raw_type, "转账")
        is_fraud = str(row.get("isFraud") or "0").strip() == "1"
        is_flagged = str(row.get("isFlaggedFraud") or "0").strip() == "1"

        try:
            old_bal = float(row.get("oldbalanceOrg") or 0)
            new_bal = float(row.get("newbalanceOrig") or 0)
        except ValueError:
            old_bal, new_bal = 0.0, 0.0

        drained_account = (
            raw_type in ("TRANSFER", "CASH_OUT")
            and old_bal >= 250_000.0
            and new_bal <= 1.0
        )

        if is_fraud or is_flagged or drained_account:
            risk_level = "高"
        elif raw_type == "TRANSFER" or amount >= 250_000.0:
            risk_level = "中"
        else:
            risk_level = "低"

        # Map PaySim step + row sequence into 09:30:00 – 15:00:00 EOD session window
        step_val = int(float(row.get("step") or 1))
        offset_sec = ((step_val - 1) * 1800 + idx * 7) % (5 * 3600 + 1800)
        total_sec = 9 * 3600 + 30 * 60 + offset_sec
        hh, mm, ss = total_sec // 3600, (total_sec % 3600) // 60, total_sec % 60

        records.append(
            {
                "tx_id": f"PS{idx:08d}",
                "account_id": account_id,
                "tx_type": tx_type,
                "amount": amount,
                "risk_level": risk_level,
                "tx_time": f"2026-12-02 {hh:02d}:{mm:02d}:{ss:02d}",
            }
        )
    return records


def _parse_standard_rows(
    reader: csv.DictReader[str],
    headers: set[str],
    max_rows: int,
) -> list[dict[str, Any]]:
    def pick(row: dict[str, Any], candidates: tuple[str, ...]) -> str:
        for key in candidates:
            if key in row and row[key] is not None:
                return str(row[key]).strip()
        return ""

    amount_keys = ("amount", "交易金额", "金额")
    account_keys = ("account_id", "账户ID", "账户", "account")
    if not (headers.intersection(amount_keys) and headers.intersection(account_keys)):
        raise ValidationError(
            "不支持的 CSV 列格式：需包含 PaySim 字段（type, amount, nameOrig）或标准字段（account_id/账户ID, amount/交易金额）",
            code="UNSUPPORTED_CSV_SCHEMA",
        )

    records: list[dict[str, Any]] = []
    for idx, row in enumerate(reader, start=1):
        if len(records) >= max_rows:
            break
        account_id = pick(row, account_keys)
        amount_str = pick(row, amount_keys)
        try:
            amount = round(float(amount_str), 2)
        except ValueError:
            continue
        if not account_id or amount <= 0:
            continue

        tx_id = pick(row, ("tx_id", "流水号", "id")) or f"CSV{idx:07d}"
        raw_type = pick(row, ("tx_type", "交易类型", "type"))
        tx_type = STANDARD_TYPE_MAP.get(raw_type.upper(), STANDARD_TYPE_MAP.get(raw_type, "转账"))

        raw_risk = pick(row, ("risk_level", "账户风险等级", "风险等级", "risk"))
        risk_level = STANDARD_RISK_MAP.get(
            raw_risk.upper(),
            STANDARD_RISK_MAP.get(raw_risk, "高" if amount >= 500_000 else "低"),
        )

        tx_time = pick(row, ("tx_time", "交易时间", "timestamp"))
        if not tx_time:
            offset_sec = (idx * 9) % (5 * 3600 + 1800)
            total_sec = 9 * 3600 + 30 * 60 + offset_sec
            hh, mm, ss = total_sec // 3600, (total_sec % 3600) // 60, total_sec % 60
            tx_time = f"2026-12-02 {hh:02d}:{mm:02d}:{ss:02d}"

        records.append(
            {
                "tx_id": tx_id,
                "account_id": account_id,
                "tx_type": tx_type,
                "amount": amount,
                "risk_level": risk_level,
                "tx_time": tx_time,
            }
        )
    return records
