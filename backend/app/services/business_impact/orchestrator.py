from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Mapping, Any

from .analytics import build_business_impact_summary
from .financial import calculate_financial_impact, parse_decimal
from .models import (
    ASSESSMENT_VERSION,
    BusinessImpactAssessment,
    BusinessImpactSummary,
    FinancialEvidence,
    RiskAssessment,
    SeverityAssessment,
)
from .risk import RISK_CONFIG_VERSION, RiskConfig, assess_risk
from .severity import SEVERITY_CONFIG_VERSION, SeverityConfig, assess_severity


def evidence_from_dict(data: Mapping[str, Any]) -> FinancialEvidence:
    discrepancy_id = str(data.get("discrepancy_id") or data.get("id") or "")
    if not discrepancy_id:
        raise ValueError("discrepancy_id is required.")
    field = str(data.get("field") or "unclassified")

    def optional_decimal(name: str) -> Decimal | None:
        value = data.get(name)
        if value is None or value == "":
            return None
        return parse_decimal(value, field_name=name)

    source_amount = optional_decimal("source_amount")
    target_amount = optional_decimal("target_amount")
    currency = data.get("currency")
    currency = str(currency).strip().upper() if currency else None

    return FinancialEvidence(
        discrepancy_id=discrepancy_id,
        field=field,
        source_amount=source_amount,
        target_amount=target_amount,
        currency=currency,
        transaction_id=str(data["transaction_id"]) if data.get("transaction_id") is not None else None,
        batch_id=str(data["batch_id"]) if data.get("batch_id") is not None else None,
        category=str(data.get("category") or "unclassified"),
        source_system=str(data["source_system"]) if data.get("source_system") else None,
        target_system=str(data["target_system"]) if data.get("target_system") else None,
        missing_source_record=bool(data.get("missing_source_record", False)),
        missing_target_record=bool(data.get("missing_target_record", False)),
        duplicate_exposure_id=str(data["duplicate_exposure_id"]) if data.get("duplicate_exposure_id") else None,
        reversal=bool(data.get("reversal", False)),
        refund=bool(data.get("refund", False)),
    )


def optional_decimal_config(data: Mapping[str, Any], name: str) -> Decimal | None:
    value = data.get(name)
    if value is None:
        return None
    return parse_decimal(value, field_name=name)


def assess_business_impact(
    evidence_items: Iterable[Mapping[str, Any] | FinancialEvidence],
    *,
    severity_config: SeverityConfig | None = None,
    risk_config: RiskConfig | None = None,
) -> tuple[list[BusinessImpactAssessment], BusinessImpactSummary]:
    assessments: list[BusinessImpactAssessment] = []
    for raw in evidence_items:
        evidence = raw if isinstance(raw, FinancialEvidence) else evidence_from_dict(raw)
        impact = calculate_financial_impact(evidence)

        business_criticality = optional_decimal_config(raw, "business_criticality") if isinstance(raw, Mapping) else None
        data_quality_severity = optional_decimal_config(raw, "data_quality_severity") if isinstance(raw, Mapping) else None

        if impact.status != "complete":
            severity = SeverityAssessment(
                severity=None,
                status="incomplete",
                reason_codes=tuple(dict.fromkeys(impact.reason_codes)),
                config_version=SEVERITY_CONFIG_VERSION,
            )
            risk = RiskAssessment(
                risk_score=None,
                risk_level=None,
                status="incomplete",
                factors=(),
                reason_codes=tuple(dict.fromkeys(impact.reason_codes)),
                config_version=RISK_CONFIG_VERSION,
            )
        else:
            severity = assess_severity(
                absolute_exposure=impact.gross_absolute_exposure,
                percentage_difference=impact.percentage_difference,
                missing_record=evidence.missing_source_record or evidence.missing_target_record,
                category=evidence.category,
                business_criticality=business_criticality,
                data_reliability=(Decimal("100") - data_quality_severity if data_quality_severity is not None else None),
                currency_available=evidence.currency is not None,
                config=severity_config,
            )

            risk = assess_risk(
                absolute_exposure=impact.gross_absolute_exposure,
                percentage_difference=impact.percentage_difference,
                missing_record=evidence.missing_source_record or evidence.missing_target_record,
                business_criticality=business_criticality,
                data_quality_severity=data_quality_severity,
                currency_available=evidence.currency is not None,
                config=risk_config,
            )

        explanations: list[str] = []
        explanations.append(f"Difference basis: {impact.difference_basis} (target minus source).")
        explanations.append(f"Currency: {impact.currency or 'unknown'}.")
        explanations.extend(impact.reason_codes)
        explanations.extend(severity.reason_codes)
        explanations.extend(risk.reason_codes)

        assessments.append(BusinessImpactAssessment(
            discrepancy_id=evidence.discrepancy_id,
            transaction_id=evidence.transaction_id,
            batch_id=evidence.batch_id,
            category=evidence.category,
            source_system=evidence.source_system,
            target_system=evidence.target_system,
            financial_impact=impact,
            severity=severity,
            risk=risk,
            explanation=tuple(dict.fromkeys(explanations)),
        ))

    return assessments, build_business_impact_summary(assessments)


def assess_persisted_report_payload(
    payload: Mapping[str, Any],
    *,
    currency: str | None,
    financial_fields: Iterable[str],
) -> tuple[list[BusinessImpactAssessment], BusinessImpactSummary]:
    if not currency:
        raise ValueError("currency is required when assessing a persisted report.")
    fields = {str(field).strip().lower() for field in financial_fields if str(field).strip()}
    if not fields:
        raise ValueError("At least one financial field is required.")

    source = payload.get("source") if isinstance(payload.get("source"), Mapping) else {}
    target = payload.get("target") if isinstance(payload.get("target"), Mapping) else {}
    source_system = str(source.get("system_name") or "Unknown")
    target_system = str(target.get("system_name") or "Unknown")

    source_records = payload.get("source_records") or []
    target_records = payload.get("target_records") or []
    evidence_items: list[dict[str, Any]] = []

    outcomes = payload.get("outcomes") or []
    for outcome_index, outcome in enumerate(outcomes):
        if not isinstance(outcome, Mapping):
            continue
        reconciliation = outcome.get("reconciliation") or {}
        source_reference = outcome.get("source_reference") or {}
        target_reference = outcome.get("target_reference")
        transaction_id = source_reference.get("record_id") if isinstance(source_reference, Mapping) else None
        duplicate_exposure_id = f"source:{outcome_index}:{transaction_id}" if transaction_id is not None else f"outcome:{outcome_index}"

        discrepancies = reconciliation.get("discrepancies") or []
        for discrepancy_index, discrepancy in enumerate(discrepancies):
            if not isinstance(discrepancy, Mapping):
                continue
            field = str(discrepancy.get("field") or "").strip().lower()
            if field not in fields:
                continue
            evidence_items.append({
                "discrepancy_id": f"{payload.get('report_id', 'report')}:{outcome_index}:{discrepancy_index}",
                "field": field,
                "source_amount": discrepancy.get("source_value"),
                "target_amount": discrepancy.get("target_value"),
                "currency": currency,
                "transaction_id": transaction_id,
                "batch_id": None,
                "category": field,
                "source_system": source_system,
                "target_system": target_system,
                "missing_source_record": reconciliation.get("status") == "missing_target",
                "missing_target_record": target_reference is None,
                "duplicate_exposure_id": duplicate_exposure_id,
            })

    if not evidence_items:
        return [], build_business_impact_summary([])
    return assess_business_impact(evidence_items)
