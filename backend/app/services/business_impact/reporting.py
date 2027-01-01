from __future__ import annotations

from decimal import Decimal
import csv
import io
import json
from typing import Iterable

import pandas as pd

from .models import BusinessImpactAssessment


SEVERITY_RANK = {"Critical": 5, "High": 4, "Medium": 3, "Low": 2, "Informational": 1, "Unknown": 0}

ASSESSMENT_EXPORT_FIELDS = (
    "discrepancy_id", "transaction_id", "target_transaction_id", "batch_id", "report_id", "category",
    "source_system", "target_system", "currency", "net_difference",
    "gross_absolute_exposure", "percentage_difference",
    "unmatched_financial_value", "reconciled_financial_value",
    "potential_financial_exposure", "exposure_id", "financial_status", "severity",
    "severity_status", "risk_score", "risk_level", "risk_status",
    "severity_config_version", "risk_config_version", "config_version",
    "explanation", "reason_codes",
)


def decimal_string(value: Decimal | None) -> str | None:
    return format(value, "f") if value is not None else None


def assessment_to_export_row(item: BusinessImpactAssessment) -> dict[str, object]:
    financial = item.financial_impact
    risk = item.risk
    return {
        "discrepancy_id": item.discrepancy_id,
        "transaction_id": item.transaction_id,
        "target_transaction_id": item.target_transaction_id,
        "batch_id": item.batch_id,
        "report_id": item.report_id,
        "category": item.category,
        "source_system": item.source_system,
        "target_system": item.target_system,
        "currency": financial.currency,
        "net_difference": decimal_string(financial.net_difference),
        "gross_absolute_exposure": decimal_string(financial.gross_absolute_exposure),
        "percentage_difference": decimal_string(financial.percentage_difference),
        "unmatched_financial_value": decimal_string(financial.unmatched_financial_value),
        "reconciled_financial_value": decimal_string(financial.reconciled_financial_value),
        "potential_financial_exposure": decimal_string(financial.potential_financial_exposure),
        "exposure_id": financial.exposure_id,
        "financial_status": financial.status,
        "severity": item.severity.severity,
        "severity_status": item.severity.status,
        "risk_score": decimal_string(risk.risk_score),
        "risk_level": risk.risk_level,
        "risk_status": risk.status,
        "severity_config_version": item.severity.config_version,
        "risk_config_version": risk.config_version,
        "config_version": risk.config_version,
        "explanation": " | ".join(item.explanation),
        "reason_codes": "|".join(financial.reason_codes + item.severity.reason_codes + risk.reason_codes),
    }


def filter_priority_assessments(
    assessments: Iterable[BusinessImpactAssessment],
    *,
    risk_level: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    source_system: str | None = None,
    transaction_id: str | None = None,
    batch_id: str | None = None,
) -> list[BusinessImpactAssessment]:
    items = list(assessments)
    if risk_level:
        items = [item for item in items if item.risk.risk_level == risk_level]
    if severity:
        items = [item for item in items if item.severity.severity == severity]
    if category:
        items = [item for item in items if item.category == category]
    if source_system:
        items = [item for item in items if item.source_system == source_system]
    if transaction_id:
        items = [item for item in items if item.transaction_id == transaction_id]
    if batch_id:
        items = [item for item in items if item.batch_id == batch_id]
    return items


def sort_priority_assessments(
    assessments: Iterable[BusinessImpactAssessment],
) -> list[BusinessImpactAssessment]:
    def key(item: BusinessImpactAssessment) -> tuple:
        risk = item.risk.risk_score if item.risk.risk_score is not None else Decimal("-1")
        exposure = item.financial_impact.gross_absolute_exposure or Decimal("-1")
        percentage = item.financial_impact.percentage_difference
        percentage_key = abs(percentage) if percentage is not None else Decimal("-1")
        severity = item.severity.severity or "Unknown"
        return (
            -risk,
            -exposure,
            -percentage_key,
            -SEVERITY_RANK[severity],
            item.category,
            item.source_system or "",
            item.transaction_id or "",
            item.batch_id or "",
            item.discrepancy_id,
        )

    return sorted(assessments, key=key)


def paginate_assessments(
    assessments: Iterable[BusinessImpactAssessment],
    *,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[BusinessImpactAssessment], int]:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 100:
        raise ValueError("limit must be an integer between 1 and 100.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer.")
    items = list(assessments)
    return items[offset:offset + limit], len(items)


def export_assessments_json(items: Iterable[BusinessImpactAssessment]) -> bytes:
    rows = [assessment_to_export_row(item) for item in items]
    return json.dumps(rows, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")


def export_assessments_csv(items: Iterable[BusinessImpactAssessment]) -> bytes:
    rows = [assessment_to_export_row(item) for item in items]
    if not rows:
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=ASSESSMENT_EXPORT_FIELDS)
        writer.writeheader()
        return output.getvalue().encode("utf-8")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def export_assessments_excel(items: Iterable[BusinessImpactAssessment]) -> bytes:
    rows = [assessment_to_export_row(item) for item in items]
    dataframe = pd.DataFrame(rows, columns=ASSESSMENT_EXPORT_FIELDS)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="Priority")
    return output.getvalue()
