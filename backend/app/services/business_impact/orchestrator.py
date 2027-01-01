from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Mapping, Any
import pandas as pd

from .analytics import build_business_impact_summary
from .financial import calculate_financial_impact, normalize_currency, parse_decimal
from .models import (
    BusinessImpactAssessment,
    BusinessImpactSummary,
    FinancialEvidence,
)
from .risk import RiskConfig, assess_risk
from .severity import SeverityConfig, assess_severity


def evidence_from_dict(data: Mapping[str, Any]) -> FinancialEvidence:
    discrepancy_id = str(data.get("discrepancy_id") or data.get("id") or "").strip()
    if not discrepancy_id:
        raise ValueError("discrepancy_id is required and must not be whitespace-only.")
    raw_field = data.get("field")
    if raw_field is None:
        field = "unclassified"
    else:
        field = str(raw_field).strip()
        if not field:
            raise ValueError("field must not be whitespace-only.")

    duplicate_exposure_id = data.get("duplicate_exposure_id")
    if duplicate_exposure_id is not None:
        duplicate_exposure_id = str(duplicate_exposure_id).strip()
        if not duplicate_exposure_id:
            raise ValueError("duplicate_exposure_id must not be whitespace-only.")

    def optional_decimal(name: str) -> Decimal | None:
        value = data.get(name)
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        try:
            missing = pd.isna(value)
            if not hasattr(missing, "__len__") and bool(missing):
                return None
        except (TypeError, ValueError):
            pass
        return parse_decimal(value, field_name=name)

    source_amount = optional_decimal("source_amount")
    target_amount = optional_decimal("target_amount")
    currency = normalize_currency(data.get("currency"))

    def strict_boolean(name: str) -> bool:
        value = data.get(name, False)
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be a boolean.")
        return value

    return FinancialEvidence(
        discrepancy_id=discrepancy_id,
        field=field,
        source_amount=source_amount,
        target_amount=target_amount,
        currency=currency,
        transaction_id=str(data["transaction_id"]) if data.get("transaction_id") is not None else None,
        target_transaction_id=str(data["target_transaction_id"]) if data.get("target_transaction_id") is not None else None,
        report_id=str(data["report_id"]) if data.get("report_id") is not None else None,
        batch_id=str(data["batch_id"]) if data.get("batch_id") is not None else None,
        category=str(data.get("category") or "unclassified"),
        source_system=str(data["source_system"]) if data.get("source_system") else None,
        target_system=str(data["target_system"]) if data.get("target_system") else None,
        missing_source_record=strict_boolean("missing_source_record"),
        missing_target_record=strict_boolean("missing_target_record"),
        reversal=strict_boolean("reversal"),
        refund=strict_boolean("refund"),
        duplicate_exposure_id=duplicate_exposure_id,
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
            severity = assess_severity(
                absolute_exposure=None,
                percentage_difference=None,
                missing_record=evidence.missing_source_record or evidence.missing_target_record,
                category=evidence.category,
                business_criticality=business_criticality,
                data_reliability=(Decimal("100") - data_quality_severity if data_quality_severity is not None else None),
                currency_available=evidence.currency is not None,
                config=severity_config,
            )
            risk = assess_risk(
                absolute_exposure=None,
                percentage_difference=None,
                missing_record=evidence.missing_source_record or evidence.missing_target_record,
                business_criticality=business_criticality,
                data_quality_severity=data_quality_severity,
                currency_available=evidence.currency is not None,
                config=risk_config,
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
            target_transaction_id=evidence.target_transaction_id,
            batch_id=evidence.batch_id,
            report_id=evidence.report_id,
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
    if currency is None:
        raise ValueError("currency is required when assessing a persisted report.")
    normalized_currency = normalize_currency(currency)
    if normalized_currency is None:
        raise ValueError("currency is required when assessing a persisted report.")
    currency = normalized_currency

    normalized_fields: set[str] = set()
    for field in financial_fields:
        if not isinstance(field, str):
            raise ValueError("financial_fields must contain only strings.")
        normalized_field = field.strip().lower()
        if not normalized_field:
            raise ValueError("financial_fields must not contain whitespace-only names.")
        normalized_fields.add(normalized_field)
    fields = normalized_fields

    if not fields:
        raise ValueError("At least one financial field is required.")

    source = payload.get("source") if isinstance(payload.get("source"), Mapping) else {}
    target = payload.get("target") if isinstance(payload.get("target"), Mapping) else {}
    source_system = str(source.get("system_name") or "Unknown")
    target_system = str(target.get("system_name") or "Unknown")

    evidence_items: list[dict[str, Any]] = []

    outcomes = payload.get("outcomes")
    if outcomes is None:
        outcomes = []
    elif not isinstance(outcomes, list):
        raise ValueError("outcomes must be a list.")

    for outcome_index, outcome in enumerate(outcomes):
        if not isinstance(outcome, Mapping):
            raise ValueError(f"Outcome at index {outcome_index} must be a mapping.")

        reconciliation = outcome.get("reconciliation")
        if reconciliation is None:
            reconciliation = {}
        if not isinstance(reconciliation, Mapping):
            raise ValueError("reconciliation must be a mapping.")

        source_reference = outcome.get("source_reference")
        target_reference = outcome.get("target_reference")
        if source_reference is not None and not isinstance(source_reference, Mapping):
            raise ValueError("source_reference must be a mapping or null.")
        if target_reference is not None and not isinstance(target_reference, Mapping):
            raise ValueError("target_reference must be a mapping or null.")

        transaction_id = source_reference.get("record_id") if isinstance(source_reference, Mapping) else None
        target_transaction_id = target_reference.get("record_id") if isinstance(target_reference, Mapping) else None
        report_id = payload.get("report_id")

        discrepancies = reconciliation.get("discrepancies") or []
        if not isinstance(discrepancies, list):
            raise ValueError("discrepancies must be a list.")

        for discrepancy_index, discrepancy in enumerate(discrepancies):
            if not isinstance(discrepancy, Mapping):
                raise ValueError(
                    f"Persisted reconciliation discrepancy at index {discrepancy_index} must be a mapping."
                )
            raw_field = discrepancy.get("field")
            if not isinstance(raw_field, str):
                raise ValueError("discrepancy field must be a non-empty string.")
            normalized_field = raw_field.strip().lower()
            if not normalized_field:
                raise ValueError("discrepancy field must not be whitespace-only.")

        reconciliation_status = reconciliation.get("status")
        if reconciliation_status not in {"matched", "discrepancy", "missing_target", "review_required"}:
            raise ValueError(f"Unsupported reconciliation status: {reconciliation_status}.")

        if reconciliation_status == "missing_target":
            discrepancies_by_field = {
                str(discrepancy.get("field") or "").strip().lower(): discrepancy
                for discrepancy in discrepancies
            }
            for field_index, field in enumerate(sorted(fields)):
                discrepancy = discrepancies_by_field.get(field)
                evidence_items.append({
                    "discrepancy_id": f"{payload.get('report_id', 'report')}:{outcome_index}:missing_record:{field_index}",
                    "field": field,
                    "source_amount": discrepancy.get("source_value") if discrepancy is not None else None,
                    "target_amount": None,
                    "currency": currency,
                    "transaction_id": transaction_id,
                    "target_transaction_id": target_transaction_id,
                    "report_id": report_id,
                    "batch_id": None,
                    "category": field,
                    "source_system": source_system,
                    "target_system": target_system,
                    "missing_source_record": False,
                    "missing_target_record": True,
                })
            continue

        if reconciliation_status != "discrepancy":
            continue

        for discrepancy_index, discrepancy in enumerate(discrepancies):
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
                "target_transaction_id": target_transaction_id,
                "report_id": report_id,
                "batch_id": None,
                "category": field,
                "source_system": source_system,
                "target_system": target_system,
                "missing_source_record": False,
                "missing_target_record": target_reference is None,
                "duplicate_exposure_id": None,
            })

    if not evidence_items:
        return [], build_business_impact_summary([])
    return assess_business_impact(evidence_items)
