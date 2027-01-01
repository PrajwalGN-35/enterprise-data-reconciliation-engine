from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .models import SeverityAssessment

SEVERITY_CONFIG_VERSION = "8-severity-1.0"


@dataclass(frozen=True)
class SeverityConfig:
    critical_exposure: Decimal = Decimal("10000")
    high_exposure: Decimal = Decimal("1000")
    medium_exposure: Decimal = Decimal("100")
    critical_percentage: Decimal = Decimal("50")
    high_percentage: Decimal = Decimal("20")
    medium_percentage: Decimal = Decimal("5")
    missing_record_minimum: str = "High"

    def __post_init__(self) -> None:
        thresholds = (
            ("critical_exposure", self.critical_exposure),
            ("high_exposure", self.high_exposure),
            ("medium_exposure", self.medium_exposure),
            ("critical_percentage", self.critical_percentage),
            ("high_percentage", self.high_percentage),
            ("medium_percentage", self.medium_percentage),
        )
        for name, value in thresholds:
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a finite non-negative Decimal.")
        if not self.critical_exposure > self.high_exposure > self.medium_exposure:
            raise ValueError("Exposure thresholds must be strictly descending.")
        if not self.critical_percentage > self.high_percentage > self.medium_percentage:
            raise ValueError("Percentage thresholds must be strictly descending.")
        valid_minimums = {"Informational", "Low", "Medium", "High", "Critical"}
        if self.missing_record_minimum not in valid_minimums:
            raise ValueError("missing_record_minimum must be one of: Informational, Low, Medium, High, Critical.")


def assess_severity(
    *,
    absolute_exposure: Decimal | None,
    percentage_difference: Decimal | None,
    missing_record: bool = False,
    category: str = "unclassified",
    business_criticality: Decimal | None = None,
    data_reliability: Decimal | None = None,
    currency_available: bool = True,
    config: SeverityConfig | None = None,
) -> SeverityAssessment:
    config = config or SeverityConfig()
    reasons: list[str] = []

    if absolute_exposure is None or not currency_available:
        reasons.append("missing_financial_exposure" if absolute_exposure is None else "missing_currency")
        return SeverityAssessment(
            severity=None,
            status="incomplete",
            reason_codes=tuple(dict.fromkeys(reasons)),
            config_version=SEVERITY_CONFIG_VERSION,
        )

    if not isinstance(absolute_exposure, Decimal) or not absolute_exposure.is_finite():
        reasons.append("invalid_financial_exposure")
        return SeverityAssessment(
            severity=None,
            status="incomplete",
            reason_codes=tuple(reasons),
            config_version=SEVERITY_CONFIG_VERSION,
        )

    exposure = abs(absolute_exposure)
    severity_rank = 0

    if exposure >= config.critical_exposure:
        severity_rank = max(severity_rank, 4)
        reasons.append("absolute_exposure_critical_threshold")
    elif exposure >= config.high_exposure:
        severity_rank = max(severity_rank, 3)
        reasons.append("absolute_exposure_high_threshold")
    elif exposure >= config.medium_exposure:
        severity_rank = max(severity_rank, 2)
        reasons.append("absolute_exposure_medium_threshold")
    elif exposure > 0:
        severity_rank = max(severity_rank, 1)
        reasons.append("absolute_exposure_low_threshold")

    if percentage_difference is not None:
        if not isinstance(percentage_difference, Decimal) or not percentage_difference.is_finite():
            return SeverityAssessment(
                severity=None,
                status="incomplete",
                reason_codes=("invalid_percentage_difference",),
                config_version=SEVERITY_CONFIG_VERSION,
            )
        percentage = abs(percentage_difference)
        if percentage >= config.critical_percentage:
            severity_rank = max(severity_rank, 4)
            reasons.append("percentage_critical_threshold")
        elif percentage >= config.high_percentage:
            severity_rank = max(severity_rank, 3)
            reasons.append("percentage_high_threshold")
        elif percentage >= config.medium_percentage:
            severity_rank = max(severity_rank, 2)
            reasons.append("percentage_medium_threshold")

    if missing_record:
        severities = ("Informational", "Low", "Medium", "High", "Critical")
        minimum_rank = severities.index(config.missing_record_minimum)
        severity_rank = max(severity_rank, minimum_rank)
        reasons.append("missing_financial_record")

    if business_criticality is not None:
        if not isinstance(business_criticality, Decimal) or not business_criticality.is_finite() or not Decimal("0") <= business_criticality <= Decimal("100"):
            return SeverityAssessment(
                severity=None,
                status="incomplete",
                reason_codes=("invalid_business_criticality",),
                config_version=SEVERITY_CONFIG_VERSION,
            )
        if business_criticality >= Decimal("80"):
            severity_rank = max(severity_rank, 3)
            reasons.append("high_business_criticality")

    if data_reliability is not None:
        if not isinstance(data_reliability, Decimal) or not data_reliability.is_finite() or not Decimal("0") <= data_reliability <= Decimal("100"):
            return SeverityAssessment(
                severity=None,
                status="incomplete",
                reason_codes=("invalid_data_reliability",),
                config_version=SEVERITY_CONFIG_VERSION,
            )
        if data_reliability < Decimal("50"):
            severity_rank = max(severity_rank, 2)
            reasons.append("low_data_reliability")

    if category and category.lower() not in {"unclassified", "other", "informational"}:
        reasons.append("explicit_discrepancy_category")

    severities = ("Informational", "Low", "Medium", "High", "Critical")
    severity = severities[severity_rank]
    return SeverityAssessment(
        severity=severity,
        status="complete",
        reason_codes=tuple(dict.fromkeys(reasons)),
        config_version=SEVERITY_CONFIG_VERSION,
    )
