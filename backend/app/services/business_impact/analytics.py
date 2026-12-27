from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from .models import BusinessImpactAssessment, BusinessImpactSummary


def build_business_impact_summary(
    assessments: Iterable[BusinessImpactAssessment],
) -> BusinessImpactSummary:
    items = list(assessments)
    gross: dict[str, Decimal] = {}
    net: dict[str, Decimal] = {}
    unmatched: dict[str, Decimal] = {}
    severity_distribution: dict[str, int] = {}
    risk_distribution: dict[str, int] = {}
    source_impact: dict[str, dict[str, object]] = {}
    category_impact: dict[str, dict[str, object]] = {}
    seen_exposures: set[str] = set()
    affected_transactions: set[str] = set()
    incomplete_count = 0

    for item in items:
        severity = item.severity.severity or "Unknown"
        severity_distribution[severity] = severity_distribution.get(severity, 0) + 1
        risk = item.risk.risk_level or "Unavailable"
        risk_distribution[risk] = risk_distribution.get(risk, 0) + 1
        if item.severity.status != "complete" or item.risk.status != "complete":
            incomplete_count += 1
        if item.transaction_id:
            affected_transactions.add(item.transaction_id)

        exposure_id = item.financial_impact.exposure_id if hasattr(item.financial_impact, "exposure_id") else item.discrepancy_id
        if exposure_id in seen_exposures:
            continue
        seen_exposures.add(exposure_id)

        impact = item.financial_impact
        if impact.status == "complete" and impact.currency:
            gross[impact.currency] = gross.get(impact.currency, Decimal("0.00")) + (impact.gross_absolute_exposure or Decimal("0.00"))
            net[impact.currency] = net.get(impact.currency, Decimal("0.00")) + (impact.net_difference or Decimal("0.00"))
            unmatched[impact.currency] = unmatched.get(impact.currency, Decimal("0.00")) + (impact.unmatched_financial_value or Decimal("0.00"))

            source = item.source_system or "Unknown"
            source_bucket = source_impact.setdefault(source, {"count": 0, "gross_by_currency": {}, "net_by_currency": {}})
            source_bucket["count"] = int(source_bucket["count"])
            source_bucket["count"] += 1
            source_gross = source_bucket["gross_by_currency"]
            source_net = source_bucket["net_by_currency"]
            source_gross[impact.currency] = source_gross.get(impact.currency, Decimal("0.00")) + (impact.gross_absolute_exposure or Decimal("0.00"))
            source_net[impact.currency] = source_net.get(impact.currency, Decimal("0.00")) + (impact.net_difference or Decimal("0.00"))

            category = item.category or "unclassified"
            category_bucket = category_impact.setdefault(category, {"count": 0, "gross_by_currency": {}, "net_by_currency": {}})
            category_bucket["count"] = int(category_bucket["count"])
            category_bucket["count"] += 1
            category_gross = category_bucket["gross_by_currency"]
            category_net = category_bucket["net_by_currency"]
            category_gross[impact.currency] = category_gross.get(impact.currency, Decimal("0.00")) + (impact.gross_absolute_exposure or Decimal("0.00"))
            category_net[impact.currency] = category_net.get(impact.currency, Decimal("0.00")) + (impact.net_difference or Decimal("0.00"))

    reasons = ("currency_exposure_groups_are_separate",)
    if incomplete_count:
        reasons += ("incomplete_assessments_excluded_from_confirmed_totals",)

    return BusinessImpactSummary(
        total_gross_financial_exposure=gross,
        total_net_financial_difference=net,
        total_unmatched_financial_value=unmatched,
        impacted_discrepancy_count=sum(severity_distribution.values()),
        affected_transaction_count=len(affected_transactions),
        severity_distribution=severity_distribution,
        risk_distribution=risk_distribution,
        source_system_impact=source_impact,
        category_impact=category_impact,
        high_risk_count=risk_distribution.get("High", 0) + risk_distribution.get("Critical", 0),
        critical_risk_count=risk_distribution.get("Critical", 0),
        incomplete_count=incomplete_count,
        status="complete" if incomplete_count == 0 else "incomplete",
        reason_codes=reasons,
    )
