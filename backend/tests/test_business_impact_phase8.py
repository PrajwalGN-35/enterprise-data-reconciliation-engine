from decimal import Decimal

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.business_impact.financial import (
    calculate_financial_impact,
    parse_decimal,
    summarize_financial_impacts,
)
from app.services.business_impact.models import FinancialEvidence
from app.services.business_impact.orchestrator import assess_business_impact
from app.services.business_impact.reporting import (
    export_assessments_csv,
    export_assessments_json,
    export_assessments_excel,
    filter_priority_assessments,
    paginate_assessments,
    sort_priority_assessments,
)
from app.services.business_impact.risk import RiskConfig, assess_risk
from app.services.business_impact.severity import SeverityConfig, assess_severity


client = TestClient(app)


def test_decimal_financial_difference_and_gross_net():
    evidence = FinancialEvidence(
        discrepancy_id="A",
        field="amount",
        source_amount=Decimal("100.00"),
        target_amount=Decimal("105.00"),
        currency="INR",
    )
    impact = calculate_financial_impact(evidence)
    assert impact.net_difference == Decimal("5.00")
    assert impact.gross_absolute_exposure == Decimal("5.00")


def test_positive_negative_and_zero_financial_differences():
    for source, target, expected in (
        (Decimal("100"), Decimal("105"), Decimal("5.00")),
        (Decimal("105"), Decimal("100"), Decimal("-5.00")),
        (Decimal("100"), Decimal("100"), Decimal("0.00")),
    ):
        impact = calculate_financial_impact(FinancialEvidence(
            discrepancy_id="x",
            field="amount",
            source_amount=source,
            target_amount=target,
            currency="INR",
        ))
        assert impact.net_difference == expected


def test_missing_amount_or_currency_is_incomplete_not_zero():
    missing_amount = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="missing",
        field="amount",
        source_amount=None,
        target_amount=Decimal("10"),
        currency="INR",
    ))
    assert missing_amount.status == "incomplete"
    assert missing_amount.net_difference is None

    missing_currency = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="currency",
        field="amount",
        source_amount=Decimal("10"),
        target_amount=Decimal("12"),
        currency=None,
    ))
    assert missing_currency.status == "incomplete"
    assert "missing_currency" in missing_currency.reason_codes


def test_invalid_decimal_values_are_rejected():
    with pytest.raises(ValueError):
        parse_decimal(True)
    with pytest.raises(ValueError):
        parse_decimal("not-money")
    with pytest.raises(ValueError):
        parse_decimal(float("nan"))


def test_currency_separation_and_duplicate_exposure_suppression():
    a = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="A",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("110"),
        currency="INR",
        duplicate_exposure_id="txn-1",
    ))
    duplicate = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="B",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("120"),
        currency="INR",
        duplicate_exposure_id="txn-1",
    ))
    usd = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="C",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("112"),
        currency="USD",
    ))

    summary = summarize_financial_impacts([a, duplicate, usd])
    assert summary.currency_exposure["INR"]["gross_absolute_exposure"] == Decimal("10.00")
    assert summary.currency_exposure["USD"]["gross_absolute_exposure"] == Decimal("12.00")
    assert summary.duplicate_exposure_count == 1


def test_refund_and_reversal_are_explicit():
    impact = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="R",
        field="refund_amount",
        source_amount=Decimal("50"),
        target_amount=Decimal("40"),
        currency="INR",
        refund=True,
        reversal=True,
    ))
    assert "refund_or_reversal_explicit" in impact.reason_codes


def test_severity_levels_boundaries_and_missing_information():
    assert assess_severity(absolute_exposure=Decimal("10000"), percentage_difference=Decimal("50")).severity == "Critical"
    assert assess_severity(absolute_exposure=Decimal("1000"), percentage_difference=Decimal("20")).severity == "High"
    assert assess_severity(absolute_exposure=Decimal("100"), percentage_difference=Decimal("5")).severity == "Medium"
    assert assess_severity(absolute_exposure=Decimal("10"), percentage_difference=Decimal("1")).severity == "Low"

    missing = assess_severity(absolute_exposure=None, percentage_difference=None)
    assert missing.status == "incomplete"
    assert missing.severity is None


def test_invalid_severity_config_is_rejected():
    with pytest.raises(ValueError):
        SeverityConfig(critical_exposure=Decimal("10"), high_exposure=Decimal("20"))


def test_risk_scoring_normalization_boundaries_and_missing_factor():
    config = RiskConfig()
    weights = config.normalized_weights()
    assert sum(weights.values()) == Decimal("100")

    complete = assess_risk(
        absolute_exposure=Decimal("10000"),
        percentage_difference=Decimal("50"),
        missing_record=True,
        business_criticality=Decimal("100"),
        data_quality_severity=Decimal("100"),
        config=config,
    )
    assert complete.status == "complete"
    assert complete.risk_score == Decimal("100.00")
    assert complete.risk_level == "Critical"

    missing = assess_risk(
        absolute_exposure=Decimal("100"),
        percentage_difference=None,
        missing_record=False,
        business_criticality=Decimal("50"),
        data_quality_severity=Decimal("50"),
    )
    assert missing.status == "incomplete"
    assert missing.risk_score is None


def test_invalid_risk_weights_are_rejected():
    with pytest.raises(ValueError):
        RiskConfig(financial_exposure_weight=Decimal("0"), percentage_difference_weight=Decimal("0"), missing_record_weight=Decimal("0"), business_criticality_weight=Decimal("0"), data_quality_weight=Decimal("0"))


def test_assessment_summary_filter_sort_and_exports():
    assessments, summary = assess_business_impact([
        {
            "discrepancy_id": "A",
            "field": "amount",
            "source_amount": "100.00",
            "target_amount": "150.00",
            "currency": "INR",
            "category": "invoice_amount",
            "source_system": "erp",
            "transaction_id": "INV-1",
            "business_criticality": "80",
            "data_quality_severity": "50",
        },
        {
            "discrepancy_id": "B",
            "field": "amount",
            "source_amount": None,
            "target_amount": "10.00",
            "currency": "INR",
            "missing_target_record": True,
            "category": "payment_amount",
            "source_system": "payment",
            "transaction_id": "PAY-2",
            "business_criticality": "20",
            "data_quality_severity": "20",
        },
    ])

    assert summary.status == "incomplete"
    assert summary.incomplete_count >= 1
    ordered = sort_priority_assessments(assessments)
    assert ordered[0].discrepancy_id in {"A", "B"}

    filtered = filter_priority_assessments(assessments, source_system="erp")
    assert len(filtered) == 1
    page, total = paginate_assessments(filtered, limit=1, offset=0)
    assert len(page) == 1 and total == 1

    assert b"discrepancy_id" in export_assessments_csv(ordered)
    assert b"A" in export_assessments_json(ordered)


def test_api_assess_is_additive_and_preserves_existing_root_contract():
    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["message"] == "Enterprise Data Reconciliation Engine API"

    response = client.post("/business-impact/assess", json={
        "evidence": [{
            "discrepancy_id": "D-1",
            "field": "amount",
            "source_amount": "100.00",
            "target_amount": "112.00",
            "currency": "INR",
            "category": "invoice_amount",
            "source_system": "erp",
            "target_system": "payment",
            "transaction_id": "INV-1",
            "business_criticality": "75",
            "data_quality_severity": "40",
        }]
    })
    assert response.status_code == 200
    body = response.json()
    assert body["assessments"][0]["financial_impact"]["net_difference"] == "12.00"
    assert body["assessments"][0]["financial_impact"]["currency"] == "INR"


def test_persisted_report_payload_requires_explicit_currency_and_financial_fields():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "11111111-1111-1111-1111-111111111111",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {"status": "discrepancy", "discrepancies": [{
                "field": "invoice_amount", "source_value": "100", "target_value": "112", "status": "discrepancy"
            }]},
        }],
        "source_records": [],
        "target_records": [],
    }

    assessments, summary = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["invoice_amount"],
    )
    assert len(assessments) == 1
    assert assessments[0].financial_impact.currency == "INR"

    with pytest.raises(ValueError, match="currency is required"):
        assess_persisted_report_payload(payload, currency=None, financial_fields=["invoice_amount"])


def test_excel_export_is_generated():
    assessments, _ = assess_business_impact([{
        "discrepancy_id": "X",
        "field": "amount",
        "source_amount": "10",
        "target_amount": "12",
        "currency": "INR",
    }])
    content = export_assessments_excel(assessments)
    assert content.startswith(b"PK")


def test_api_assess_rejects_invalid_amount():
    response = client.post("/business-impact/assess", json={
        "evidence": [{
            "discrepancy_id": "D-1",
            "field": "amount",
            "source_amount": "invalid",
            "target_amount": "12.00",
            "currency": "INR",
        }]
    })
    assert response.status_code == 400


def test_orchestrator_keeps_severity_incomplete_when_financial_impact_is_incomplete():
    assessments, _ = assess_business_impact([{
        "discrepancy_id": "MISSING-AMOUNT",
        "field": "amount",
        "source_amount": None,
        "target_amount": "100.00",
        "currency": "INR",
        "missing_target_record": True,
        "business_criticality": "50",
        "data_quality_severity": "50",
    }])

    assessment = assessments[0]
    assert assessment.financial_impact.status == "incomplete"
    assert assessment.severity.status == "incomplete"
    assert assessment.severity.severity is None
    assert assessment.risk.status == "incomplete"
    assert assessment.risk.risk_score is None


def test_duplicate_exposure_count_uses_only_complete_currency_canonical_keys():
    complete_inr_a = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="INR-A",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("110"),
        currency="INR",
        duplicate_exposure_id="txn-1",
    ))
    complete_inr_duplicate = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="INR-B",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("120"),
        currency="INR",
        duplicate_exposure_id="txn-1",
    ))
    complete_usd_same_identifier = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="USD-A",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("112"),
        currency="USD",
        duplicate_exposure_id="txn-1",
    ))
    incomplete_a = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="INCOMPLETE-A",
        field="amount",
        source_amount=None,
        target_amount=Decimal("100"),
        currency="INR",
        duplicate_exposure_id="txn-incomplete",
    ))
    incomplete_duplicate = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="INCOMPLETE-B",
        field="amount",
        source_amount=None,
        target_amount=Decimal("100"),
        currency="INR",
        duplicate_exposure_id="txn-incomplete",
    ))

    summary = summarize_financial_impacts([
        complete_inr_a,
        complete_inr_duplicate,
        complete_usd_same_identifier,
        incomplete_a,
        incomplete_duplicate,
    ])

    assert summary.duplicate_exposure_count == 1
