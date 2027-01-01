from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.business_impact_schemas import (
    BusinessImpactAssessRequest,
    BusinessImpactReportRequest,
)
from app.core.database import get_db
from app.services.business_impact.analytics import build_business_impact_summary
from app.services.business_impact.orchestrator import (
    assess_business_impact,
    assess_persisted_report_payload,
)
from app.services.business_impact.reporting import (
    export_assessments_csv,
    export_assessments_excel,
    export_assessments_json,
    filter_priority_assessments,
    paginate_assessments,
    sort_priority_assessments,
)
from app.services.reconciliation.reporting import (
    CrossSystemReportError,
    CrossSystemReportPayloadError,
    retrieve_cross_system_report,
)


router = APIRouter(prefix="/business-impact", tags=["Business Impact"])


def _decimal(value: Decimal | None) -> str | None:
    return format(value, "f") if value is not None else None


def _assessment_payload(item: Any) -> dict[str, Any]:
    financial = item.financial_impact
    return {
        "discrepancy_id": item.discrepancy_id,
        "transaction_id": item.transaction_id,
        "target_transaction_id": item.target_transaction_id,
        "batch_id": item.batch_id,
        "report_id": item.report_id,
        "category": item.category,
        "source_system": item.source_system,
        "target_system": item.target_system,
        "financial_impact": {
            "status": financial.status,
            "currency": financial.currency,
            "net_difference": _decimal(financial.net_difference),
            "gross_absolute_exposure": _decimal(financial.gross_absolute_exposure),
            "percentage_difference": _decimal(financial.percentage_difference),
            "unmatched_financial_value": _decimal(financial.unmatched_financial_value),
            "reconciled_financial_value": _decimal(financial.reconciled_financial_value),
            "potential_financial_exposure": _decimal(financial.potential_financial_exposure),
            "difference_basis": financial.difference_basis,
            "reason_codes": list(financial.reason_codes),
            "exposure_id": financial.exposure_id,
        },
        "severity": {
            "severity": item.severity.severity,
            "status": item.severity.status,
            "reason_codes": list(item.severity.reason_codes),
            "config_version": item.severity.config_version,
        },
        "risk": {
            "risk_score": _decimal(item.risk.risk_score),
            "risk_level": item.risk.risk_level,
            "status": item.risk.status,
            "reason_codes": list(item.risk.reason_codes),
            "config_version": item.risk.config_version,
            "factors": [
                {
                    "name": factor.name,
                    "available": factor.available,
                    "normalized_value": _decimal(factor.normalized_value),
                    "weight": _decimal(factor.weight),
                    "contribution": _decimal(factor.contribution),
                    "reason_codes": list(factor.reason_codes),
                }
                for factor in item.risk.factors
            ],
        },
        "explanation": list(item.explanation),
    }


def _summary_payload(summary: Any) -> dict[str, Any]:
    def currency_map(values: dict[str, Decimal]) -> dict[str, str]:
        return {currency: _decimal(value) or "0.00" for currency, value in values.items()}

    def grouped(groups: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {
            name: {
                key:
                    {currency: _decimal(value) or "0.00" for currency, value in bucket.items()}
                    if key in {"gross_by_currency", "net_by_currency"}
                    else bucket
                for key, bucket in group.items()
            }
            for name, group in groups.items()
        }

    return {
        "total_gross_financial_exposure": currency_map(summary.total_gross_financial_exposure),
        "total_net_financial_difference": currency_map(summary.total_net_financial_difference),
        "total_unmatched_financial_value": currency_map(summary.total_unmatched_financial_value),
        "impacted_discrepancy_count": summary.impacted_discrepancy_count,
        "affected_transaction_count": summary.affected_transaction_count,
        "severity_distribution": summary.severity_distribution,
        "risk_distribution": summary.risk_distribution,
        "source_system_impact": grouped(summary.source_system_impact),
        "category_impact": grouped(summary.category_impact),
        "high_risk_count": summary.high_risk_count,
        "critical_risk_count": summary.critical_risk_count,
        "incomplete_count": summary.incomplete_count,
        "status": summary.status,
        "reason_codes": list(summary.reason_codes),
        "assessment_version": "8.0.0",
    }


@router.post("/assess")
def assess(request: BusinessImpactAssessRequest):
    try:
        assessments, summary = assess_business_impact(
            [item.model_dump(exclude_none=False) for item in request.evidence]
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "assessments": [_assessment_payload(item) for item in assessments],
        "summary": _summary_payload(summary),
    }


def _assess_report(db: Session, report_id: str, request: BusinessImpactReportRequest):
    try:
        payload = retrieve_cross_system_report(db, report_id)
    except CrossSystemReportPayloadError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except CrossSystemReportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload is None:
        raise HTTPException(status_code=404, detail=f"Cross-system report '{report_id}' not found.")

    try:
        assessments, summary = assess_persisted_report_payload(
            payload,
            currency=request.currency,
            financial_fields=request.financial_fields,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return assessments, summary


@router.post("/reports/{report_id}/assess")
def assess_existing_report(
    report_id: str,
    request: BusinessImpactReportRequest,
    db: Session = Depends(get_db),
):
    assessments, summary = _assess_report(db, report_id, request)
    return {
        "assessments": [_assessment_payload(item) for item in assessments],
        "summary": _summary_payload(summary),
    }


@router.post("/reports/{report_id}/summary")
def get_existing_report_summary(
    report_id: str,
    request: BusinessImpactReportRequest,
    db: Session = Depends(get_db),
):
    _, summary = _assess_report(db, report_id, request)
    return _summary_payload(summary)


@router.post("/reports/{report_id}/priority")
def get_existing_report_priority(
    report_id: str,
    request: BusinessImpactReportRequest,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    risk_level: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    source_system: str | None = None,
    transaction_id: str | None = None,
    batch_id: str | None = None,
    db: Session = Depends(get_db),
):
    assessments, _ = _assess_report(db, report_id, request)
    filtered = filter_priority_assessments(
        assessments,
        risk_level=risk_level,
        severity=severity,
        category=category,
        source_system=source_system,
        transaction_id=transaction_id,
        batch_id=batch_id,
    )
    sorted_items = sort_priority_assessments(filtered)
    page, total = paginate_assessments(sorted_items, limit=limit, offset=offset)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_assessment_payload(item) for item in page],
    }


@router.post("/reports/{report_id}/export")
def export_existing_report(
    report_id: str,
    request: BusinessImpactReportRequest,
    format: str = Query(default="json", pattern="^(json|csv|xlsx)$"),
    db: Session = Depends(get_db),
):
    assessments, _ = _assess_report(db, report_id, request)
    sorted_items = sort_priority_assessments(assessments)
    if format == "csv":
        content = export_assessments_csv(sorted_items)
        return Response(content=content, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=business-impact.csv"})
    if format == "xlsx":
        content = export_assessments_excel(sorted_items)
        return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=business-impact.xlsx"})
    content = export_assessments_json(sorted_items)
    return Response(content=content, media_type="application/json", headers={"Content-Disposition": "attachment; filename=business-impact.json"})
