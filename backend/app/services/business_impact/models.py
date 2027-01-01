from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


ASSESSMENT_VERSION = "8.0.0"


def normalize_field_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("field must be a string.")
    normalized = value.strip().lower()
    if not normalized:
        raise ValueError("field must not be whitespace-only.")
    return normalized


@dataclass(frozen=True)
class FinancialEvidence:
    discrepancy_id: str
    field: str
    source_amount: Decimal | None = None
    target_amount: Decimal | None = None
    currency: str | None = None
    transaction_id: str | None = None
    batch_id: str | None = None
    category: str = "unclassified"
    source_system: str | None = None
    target_system: str | None = None
    missing_source_record: bool = False
    missing_target_record: bool = False
    duplicate_exposure_id: str | None = None
    reversal: bool = False
    refund: bool = False
    report_id: str | None = None
    target_transaction_id: str | None = None

    def __post_init__(self) -> None:
        discrepancy_id = self.discrepancy_id
        if not isinstance(discrepancy_id, str):
            raise ValueError("discrepancy_id must be a string.")
        discrepancy_id = discrepancy_id.strip()
        if not discrepancy_id:
            raise ValueError("discrepancy_id must not be whitespace-only.")

        field = normalize_field_name(self.field)

        duplicate_exposure_id = self.duplicate_exposure_id
        if duplicate_exposure_id is not None:
            if not isinstance(duplicate_exposure_id, str):
                raise ValueError("duplicate_exposure_id must be a string.")
            duplicate_exposure_id = duplicate_exposure_id.strip()
            if not duplicate_exposure_id:
                raise ValueError("duplicate_exposure_id must not be whitespace-only.")

        object.__setattr__(self, "discrepancy_id", discrepancy_id)
        object.__setattr__(self, "field", field)
        object.__setattr__(self, "duplicate_exposure_id", duplicate_exposure_id)


@dataclass(frozen=True)
class FinancialImpact:
    discrepancy_id: str
    status: str
    currency: str | None
    net_difference: Decimal | None
    gross_absolute_exposure: Decimal | None
    percentage_difference: Decimal | None
    unmatched_financial_value: Decimal | None
    reconciled_financial_value: Decimal | None
    potential_financial_exposure: Decimal | None
    difference_basis: str
    reason_codes: tuple[str, ...]
    transaction_id: str | None = None
    batch_id: str | None = None
    exposure_id: str | None = None


@dataclass(frozen=True)
class FinancialImpactSummary:
    currency_exposure: dict[str, dict[str, Decimal | int | None]]
    impacted_discrepancy_count: int
    impacted_transaction_count: int
    duplicate_exposure_count: int
    status: str
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class SeverityAssessment:
    severity: str | None
    status: str
    reason_codes: tuple[str, ...]
    config_version: str


@dataclass(frozen=True)
class RiskFactor:
    name: str
    available: bool
    normalized_value: Decimal | None
    weight: Decimal
    contribution: Decimal | None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RiskAssessment:
    risk_score: Decimal | None
    risk_level: str | None
    status: str
    factors: tuple[RiskFactor, ...]
    reason_codes: tuple[str, ...]
    config_version: str


@dataclass(frozen=True)
class BusinessImpactAssessment:
    discrepancy_id: str
    transaction_id: str | None
    batch_id: str | None
    category: str
    source_system: str | None
    target_system: str | None
    financial_impact: FinancialImpact
    severity: SeverityAssessment
    risk: RiskAssessment
    explanation: tuple[str, ...]
    target_transaction_id: str | None = None
    report_id: str | None = None


@dataclass(frozen=True)
class BusinessImpactSummary:
    total_gross_financial_exposure: dict[str, Decimal]
    total_net_financial_difference: dict[str, Decimal]
    total_unmatched_financial_value: dict[str, Decimal]
    impacted_discrepancy_count: int
    affected_transaction_count: int
    severity_distribution: dict[str, int]
    risk_distribution: dict[str, int]
    source_system_impact: dict[str, dict[str, Any]]
    category_impact: dict[str, dict[str, Any]]
    high_risk_count: int
    critical_risk_count: int
    incomplete_count: int
    status: str
    reason_codes: tuple[str, ...]
