from decimal import Decimal
import io
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.business_impact.financial import (
    calculate_financial_impact,
    normalize_currency,
    parse_decimal,
    quantize_money,
    summarize_financial_impacts,
)
from app.services.business_impact.models import BusinessImpactAssessment, FinancialEvidence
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


def test_direct_missing_source_and_missing_target_remain_incomplete():
    assessments, _ = assess_business_impact([
        {
            "discrepancy_id": "MISSING-SOURCE",
            "field": "amount",
            "source_amount": None,
            "target_amount": "100.00",
            "currency": "INR",
            "missing_source_record": True,
            "business_criticality": "50",
            "data_quality_severity": "50",
        },
        {
            "discrepancy_id": "MISSING-TARGET",
            "field": "amount",
            "source_amount": "100.00",
            "target_amount": None,
            "currency": "INR",
            "missing_target_record": True,
            "business_criticality": "50",
            "data_quality_severity": "50",
        },
    ])

    assert [item.financial_impact.status for item in assessments] == ["incomplete", "incomplete"]
    assert all(item.severity.status == "incomplete" for item in assessments)
    assert all(item.risk.status == "incomplete" for item in assessments)
    assert all(len(item.risk.factors) == 5 for item in assessments)
    assert "missing_source_record" in assessments[0].financial_impact.reason_codes
    assert "missing_target_record" in assessments[1].financial_impact.reason_codes


def test_persisted_report_missing_target_is_mapped_as_incomplete_not_missing_source():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "22222222-2222-2222-2222-222222222222",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": None,
            "reconciliation": {"status": "missing_target", "discrepancies": []},
        }],
    }

    assessments, summary = assess_persisted_report_payload(
        payload,
        currency="inr",
        financial_fields=["invoice_amount"],
    )

    assert len(assessments) == 1
    assessment = assessments[0]
    assert assessment.financial_impact.status == "incomplete"
    assert assessment.severity.status == "incomplete"
    assert assessment.risk.status == "incomplete"
    assert "missing_target_record" in assessment.financial_impact.reason_codes
    assert "missing_source_record" not in assessment.financial_impact.reason_codes


def test_currency_normalization_accepts_lowercase_and_rejects_invalid_representations():
    from app.services.business_impact.financial import normalize_currency

    assert normalize_currency(" inr ") == "INR"
    assert normalize_currency("usd") == "USD"
    assert normalize_currency("eur") == "EUR"
    assert normalize_currency("zzz") == "ZZZ"
    assert normalize_currency(None) is None
    assert normalize_currency("") is None
    assert normalize_currency("   ") is None

    with pytest.raises(ValueError, match="three-letter"):
        normalize_currency("US")
    with pytest.raises(ValueError, match="three-letter"):
        normalize_currency("US1")
    with pytest.raises(ValueError, match="three-letter"):
        normalize_currency("!!!")
    with pytest.raises(ValueError, match="three-letter"):
        normalize_currency(123)


def test_same_transaction_with_distinct_discrepancies_remains_separate():
    amount = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="D-AMOUNT",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("110"),
        currency="INR",
        transaction_id="TX-1",
    ))
    tax = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="D-TAX",
        field="tax",
        source_amount=Decimal("100"),
        target_amount=Decimal("120"),
        currency="INR",
        transaction_id="TX-1",
    ))

    summary = summarize_financial_impacts([amount, tax])
    assert summary.duplicate_exposure_count == 0
    assert summary.currency_exposure["INR"]["gross_absolute_exposure"] == Decimal("30.00")
    assert summary.currency_exposure["INR"]["count"] == 2


def test_explicit_duplicate_exposure_id_deduplicates_analytics():
    amount = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="D-AMOUNT",
        field="amount",
        source_amount=Decimal("100"),
        target_amount=Decimal("110"),
        currency="INR",
        duplicate_exposure_id="EXPOSURE-1",
    ))
    tax = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="D-TAX",
        field="tax",
        source_amount=Decimal("100"),
        target_amount=Decimal("120"),
        currency="INR",
        duplicate_exposure_id="EXPOSURE-1",
    ))

    summary = summarize_financial_impacts([amount, tax])
    assert summary.duplicate_exposure_count == 1
    assert summary.currency_exposure["INR"]["gross_absolute_exposure"] == Decimal("10.00")


def test_severity_missing_record_minimum_is_configurable_and_validated():
    config = SeverityConfig(missing_record_minimum="Critical")
    assessment = assess_severity(
        absolute_exposure=Decimal("10"),
        percentage_difference=Decimal("1"),
        missing_record=True,
        config=config,
    )
    assert assessment.severity == "Critical"

    with pytest.raises(ValueError, match="missing_record_minimum"):
        SeverityConfig(missing_record_minimum="Urgent")


def test_api_rejects_invalid_currency_representations():
    response = client.post("/business-impact/assess", json={
        "evidence": [{
            "discrepancy_id": "D-INVALID-CURRENCY",
            "field": "amount",
            "source_amount": "100",
            "target_amount": "110",
            "currency": "US",
        }]
    })
    assert response.status_code == 400


def test_persisted_report_missing_source_status_is_not_invented():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "33333333-3333-3333-3333-333333333333",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": None,
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {"status": "missing_source", "discrepancies": []},
        }],
    }

    with pytest.raises(ValueError, match="Unsupported reconciliation status: missing_source"):
        assess_persisted_report_payload(
            payload,
            currency=" usd ",
            financial_fields=["payment_amount"],
        )


def test_persisted_report_unknown_status_is_rejected():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "44444444-4444-4444-4444-444444444444",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {"status": "unknown", "discrepancies": [{
                "field": "invoice_amount", "source_value": "100", "target_value": "112", "status": "discrepancy"
            }]},
        }],
        "source_records": [],
        "target_records": [],
    }

    with pytest.raises(ValueError, match="Unsupported reconciliation status: unknown"):
        assess_persisted_report_payload(
            payload,
            currency="INR",
            financial_fields=["invoice_amount"],
        )


def test_persisted_report_missing_target_with_discrepancies_is_assessed_once():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "55555555-5555-5555-5555-555555555555",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": None,
            "reconciliation": {
                "status": "missing_target",
                "discrepancies": [{
                    "field": "invoice_amount",
                    "source_value": "100",
                    "target_value": "112",
                    "status": "discrepancy",
                }],
            },
        }],
    }

    assessments, summary = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["invoice_amount"],
    )

    assert len(assessments) == 1
    assert assessments[0].transaction_id == "INV-1"
    assert assessments[0].financial_impact.status == "incomplete"
    assert assessments[0].severity.status == "incomplete"
    assert assessments[0].risk.status == "incomplete"
    assert summary.incomplete_count == 1


def test_quantization_failure_is_rejected():
    from app.services.business_impact.financial import quantize_money

    with pytest.raises(ValueError, match="safely quantized"):
        quantize_money(Decimal("1e1000"))


def test_risk_normalization_references_must_be_positive():
    with pytest.raises(ValueError, match="exposure_reference"):
        assess_risk(
            absolute_exposure=Decimal("100"),
            percentage_difference=Decimal("10"),
            missing_record=False,
            business_criticality=Decimal("50"),
            data_quality_severity=Decimal("50"),
            exposure_reference=Decimal("0"),
        )

    with pytest.raises(ValueError, match="percentage_reference"):
        assess_risk(
            absolute_exposure=Decimal("100"),
            percentage_difference=Decimal("10"),
            missing_record=False,
            business_criticality=Decimal("50"),
            data_quality_severity=Decimal("50"),
            percentage_reference=Decimal("0"),
        )


def test_analytics_discrepancy_count_is_distinct_from_unique_exposures():
    assessments, summary = assess_business_impact([
        {
            "discrepancy_id": "D-AMOUNT",
            "field": "amount",
            "source_amount": "100",
            "target_amount": "110",
            "currency": "INR",
            "transaction_id": "TX-1",
            "duplicate_exposure_id": "EXPOSURE-1",
            "business_criticality": "50",
            "data_quality_severity": "50",
        },
        {
            "discrepancy_id": "D-TAX",
            "field": "tax",
            "source_amount": "100",
            "target_amount": "120",
            "currency": "INR",
            "transaction_id": "TX-1",
            "duplicate_exposure_id": "EXPOSURE-1",
            "business_criticality": "50",
            "data_quality_severity": "50",
        },
    ])

    assert len(assessments) == 2
    assert summary.impacted_discrepancy_count == 2


def test_empty_csv_export_has_stable_headers():
    content = export_assessments_csv([])
    assert content.startswith(b"discrepancy_id")
    assert b"gross_absolute_exposure" in content


def test_persisted_report_traceability_preserves_report_and_target_ids():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "66666666-6666-6666-6666-666666666666",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {"status": "discrepancy", "discrepancies": [{
                "field": "invoice_amount",
                "source_value": "100",
                "target_value": "112",
                "status": "discrepancy",
            }]},
        }],
    }

    assessments, _ = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["invoice_amount"],
    )

    assert len(assessments) == 1
    assessment = assessments[0]
    assert assessment.report_id == "66666666-6666-6666-6666-666666666666"
    assert assessment.transaction_id == "INV-1"
    assert assessment.target_transaction_id == "PAY-1"
    assert assessment.batch_id is None


@pytest.mark.parametrize("currency", [123, False, [], {}])
def test_api_rejects_non_string_currency(currency):
    response = client.post("/business-impact/assess", json={
        "evidence": [{
            "discrepancy_id": "D-NONSTRING-CURRENCY",
            "field": "amount",
            "source_amount": "100",
            "target_amount": "110",
            "currency": currency,
        }]
    })
    assert response.status_code == 400


def test_business_impact_assessment_additive_fields_preserve_positional_compatibility():
    assessments, _ = assess_business_impact([{
        "discrepancy_id": "D-1",
        "field": "amount",
        "source_amount": "100",
        "target_amount": "110",
        "currency": "INR",
        "category": "invoice_amount",
        "business_criticality": "50",
        "data_quality_severity": "50",
    }])
    source = assessments[0]

    reconstructed = BusinessImpactAssessment(
        source.discrepancy_id,
        source.transaction_id,
        source.batch_id,
        source.category,
        source.source_system,
        source.target_system,
        source.financial_impact,
        source.severity,
        source.risk,
        source.explanation,
    )

    assert reconstructed.batch_id == source.batch_id
    assert reconstructed.target_transaction_id is None
    assert reconstructed.report_id is None


def test_direct_api_evidence_preserves_explicit_batch_id():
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
            "batch_id": "BATCH-DIRECT-1",
        }]
    })
    assert response.status_code == 200
    body = response.json()
    assert body["assessments"][0]["financial_impact"]["net_difference"] == "12.00"
    assert body["assessments"][0]["financial_impact"]["currency"] == "INR"
    assert body["assessments"][0]["batch_id"] == "BATCH-DIRECT-1"


def test_missing_record_flag_with_present_amounts_is_incomplete():
    impact = calculate_financial_impact(FinancialEvidence(
        discrepancy_id="MISSING-FLAG",
        field="amount",
        source_amount=Decimal("100.00"),
        target_amount=Decimal("100.00"),
        currency="INR",
        missing_target_record=True,
    ))

    assert impact.status == "incomplete"
    assert impact.net_difference is None
    assert impact.gross_absolute_exposure == Decimal("100.00")
    assert impact.unmatched_financial_value == Decimal("100.00")


def test_persisted_missing_target_preserves_source_discrepancy_amount():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "88888888-8888-8888-8888-888888888888",
        "source": {"system_name": "erp", "dataset_name": "invoices"},
        "target": {"system_name": "payment", "dataset_name": "payments"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": None,
            "reconciliation": {
                "status": "missing_target",
                "discrepancies": [{
                    "field": "invoice_amount",
                    "source_value": "100",
                    "target_value": "112",
                    "status": "discrepancy",
                }],
            },
        }],
    }

    assessments, _ = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["invoice_amount"],
    )

    impact = assessments[0].financial_impact
    assert impact.status == "incomplete"
    assert impact.gross_absolute_exposure == Decimal("100.00")
    assert impact.unmatched_financial_value == Decimal("100.00")
    assert impact.net_difference is None


def test_matched_and_review_outcomes_ignore_embedded_discrepancy_lists():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "99999999-9999-9999-9999-999999999999",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": [
            {
                "source_reference": {"record_id": "INV-1"},
                "target_reference": {"record_id": "PAY-1"},
                "reconciliation": {
                    "status": "matched",
                    "discrepancies": [{
                        "field": "invoice_amount",
                        "source_value": "100",
                        "target_value": "112",
                    }],
                },
            },
            {
                "source_reference": {"record_id": "INV-2"},
                "target_reference": None,
                "reconciliation": {
                    "status": "review_required",
                    "discrepancies": [{
                        "field": "invoice_amount",
                        "source_value": "200",
                        "target_value": "212",
                    }],
                },
            },
        ],
    }

    assessments, summary = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["invoice_amount"],
    )

    assert assessments == []
    assert summary.status == "complete"


def test_empty_excel_export_has_stable_assessment_headers():
    content = export_assessments_excel([])
    dataframe = pd.read_excel(io.BytesIO(content))

    assert "discrepancy_id" in dataframe.columns
    assert "gross_absolute_exposure" in dataframe.columns
    assert dataframe.empty


def test_pandas_missing_scalars_are_missing_financial_evidence():
    assessments, _ = assess_business_impact([{
        "discrepancy_id": "PANDAS-MISSING",
        "field": "amount",
        "source_amount": pd.NA,
        "target_amount": pd.NaT,
        "currency": "INR",
    }])

    impact = assessments[0].financial_impact
    assert impact.status == "incomplete"
    assert impact.net_difference is None
    assert "missing_amount" in impact.reason_codes


def test_missing_target_status_is_authoritative_with_target_reference():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {"status": "missing_target", "discrepancies": []},
        }],
    }

    assessments, _ = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["invoice_amount"],
    )

    assert assessments[0].financial_impact.status == "incomplete"
    assert "missing_target_record" in assessments[0].financial_impact.reason_codes


def test_export_json_includes_reconciled_potential_and_exposure_fields():
    assessments, _ = assess_business_impact([{
        "discrepancy_id": "EXPORT-FIELDS",
        "field": "amount",
        "source_amount": "100",
        "target_amount": "112",
        "currency": "INR",
    }])

    row = json.loads(export_assessments_json(assessments))[0]
    assert "reconciled_financial_value" in row
    assert "potential_financial_exposure" in row
    assert "exposure_id" in row
    assert "severity_config_version" in row
    assert "risk_config_version" in row


def test_direct_boolean_evidence_flags_must_be_real_booleans():
    with pytest.raises(ValueError, match="missing_target_record must be a boolean"):
        assess_business_impact([{
            "discrepancy_id": "BOOL-FLAG",
            "field": "amount",
            "source_amount": "100",
            "target_amount": "112",
            "currency": "INR",
            "missing_target_record": "false",
        }])


@pytest.mark.parametrize("outcomes", [{}, "bad", 123])
def test_persisted_report_rejects_malformed_outcomes_container(outcomes):
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": outcomes,
    }

    with pytest.raises(ValueError, match="outcomes must be a list"):
        assess_persisted_report_payload(
            payload,
            currency="INR",
            financial_fields=["invoice_amount"],
        )


def test_persisted_report_rejects_malformed_reconciliation_containers():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "cccccccc-cccc-cccc-cccc-cccccccccccc",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": [],
        }],
    }

    with pytest.raises(ValueError, match="reconciliation must be a mapping"):
        assess_persisted_report_payload(
            payload,
            currency="INR",
            financial_fields=["invoice_amount"],
        )


def test_api_rejects_whitespace_only_discrepancy_id_and_field():
    for evidence in (
        {
            "discrepancy_id": "   ",
            "field": "amount",
            "source_amount": "100",
            "target_amount": "112",
            "currency": "INR",
        },
        {
            "discrepancy_id": "D-1",
            "field": "   ",
            "source_amount": "100",
            "target_amount": "112",
            "currency": "INR",
        },
    ):
        response = client.post("/business-impact/assess", json={"evidence": [evidence]})
        assert response.status_code == 422


def test_direct_evidence_normalizes_surrounding_identifier_whitespace():
    from app.services.business_impact.orchestrator import evidence_from_dict

    evidence = evidence_from_dict({
        "discrepancy_id": "  D-NORMALIZED  ",
        "field": "  invoice_amount  ",
        "source_amount": "100",
        "target_amount": "112",
        "currency": "INR",
        "duplicate_exposure_id": "  EXP-1  ",
    })

    assert evidence.discrepancy_id == "D-NORMALIZED"
    assert evidence.field == "invoice_amount"
    assert evidence.duplicate_exposure_id == "EXP-1"


def test_direct_evidence_rejects_whitespace_only_canonical_identifiers():
    with pytest.raises(ValueError, match="discrepancy_id is required"):
        assess_business_impact([{
            "discrepancy_id": "   ",
            "field": "amount",
            "source_amount": "100",
            "target_amount": "112",
            "currency": "INR",
        }])

    with pytest.raises(ValueError, match="field must not be whitespace-only"):
        assess_business_impact([{
            "discrepancy_id": "D-1",
            "field": "   ",
            "source_amount": "100",
            "target_amount": "112",
            "currency": "INR",
        }])


def test_persisted_report_rejects_non_mapping_discrepancy_entry():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "dddddddd-dddd-dddd-dddd-dddddddddddd",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {
                "status": "discrepancy",
                "discrepancies": ["corrupted-entry"],
            },
        }],
    }

    with pytest.raises(ValueError, match="must be a mapping"):
        assess_persisted_report_payload(
            payload,
            currency="INR",
            financial_fields=["invoice_amount"],
        )


def test_persisted_report_rejects_whitespace_only_discrepancy_field():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {
                "status": "discrepancy",
                "discrepancies": [{
                    "field": "   ",
                    "source_value": "100",
                    "target_value": "112",
                }],
            },
        }],
    }

    with pytest.raises(ValueError, match="discrepancy field must not be whitespace-only"):
        assess_persisted_report_payload(
            payload,
            currency="INR",
            financial_fields=["invoice_amount"],
        )


def test_persisted_report_normalizes_discrepancy_field_whitespace():
    from app.services.business_impact.orchestrator import assess_persisted_report_payload

    payload = {
        "report_id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "source": {"system_name": "erp"},
        "target": {"system_name": "payment"},
        "outcomes": [{
            "source_reference": {"record_id": "INV-1"},
            "target_reference": {"record_id": "PAY-1"},
            "reconciliation": {
                "status": "discrepancy",
                "discrepancies": [{
                    "field": "  Invoice_Amount  ",
                    "source_value": "100",
                    "target_value": "112",
                }],
            },
        }],
    }

    assessments, _ = assess_persisted_report_payload(
        payload,
        currency="INR",
        financial_fields=["  INVOICE_AMOUNT  "],
    )

    assert len(assessments) == 1
    assert assessments[0].category == "invoice_amount"


def test_financial_evidence_dataclass_normalizes_canonical_identifiers():
    evidence = FinancialEvidence(
        discrepancy_id="  D-DIRECT  ",
        field="  amount  ",
        duplicate_exposure_id="  EXP-DIRECT  ",
    )

    assert evidence.discrepancy_id == "D-DIRECT"
    assert evidence.field == "amount"
    assert evidence.duplicate_exposure_id == "EXP-DIRECT"


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"discrepancy_id": "   ", "field": "amount"}, "discrepancy_id"),
        ({"discrepancy_id": "D-1", "field": "   "}, "field"),
        ({"discrepancy_id": "D-1", "field": "amount", "duplicate_exposure_id": "   "}, "duplicate_exposure_id"),
    ],
)
def test_financial_evidence_dataclass_rejects_whitespace_canonical_ids(kwargs, match):
    with pytest.raises(ValueError, match=match):
        FinancialEvidence(**kwargs)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("100", Decimal("100")),
        ("100.50", Decimal("100.50")),
        (".50", Decimal("0.50")),
        ("-125.25", Decimal("-125.25")),
        ("0", Decimal("0")),
        ("1,000", Decimal("1000")),
        ("1,234.56", Decimal("1234.56")),
        ("-12,345,678.90", Decimal("-12345678.90")),
    ],
)
def test_parse_decimal_accepts_valid_decimal_and_grouping(value, expected):
    assert parse_decimal(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "1,2",
        "1,2,3",
        "12,34,567",
        "12,345,",
        ",123",
        "123,",
        "1,,000",
        "1,00.5",
        "not-money",
    ],
)
def test_parse_decimal_rejects_malformed_comma_grouping(value):
    with pytest.raises(ValueError):
        parse_decimal(value)
