from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .models import RiskAssessment, RiskFactor


RISK_CONFIG_VERSION = "8-risk-1.0"


@dataclass(frozen=True)
class RiskConfig:
    financial_exposure_weight: Decimal = Decimal("35")
    percentage_difference_weight: Decimal = Decimal("20")
    missing_record_weight: Decimal = Decimal("20")
    business_criticality_weight: Decimal = Decimal("15")
    data_quality_weight: Decimal = Decimal("10")

    def normalized_weights(self) -> dict[str, Decimal]:
        weights = {
            "financial_exposure": self.financial_exposure_weight,
            "percentage_difference": self.percentage_difference_weight,
            "missing_record": self.missing_record_weight,
            "business_criticality": self.business_criticality_weight,
            "data_quality": self.data_quality_weight,
        }
        total = sum(weights.values(), Decimal("0"))
        if total <= 0:
            raise ValueError("Risk weights must have a positive sum.")
        return {name: (weight / total) * Decimal("100") for name, weight in weights.items()}

    def __post_init__(self) -> None:
        weights = (
            self.financial_exposure_weight,
            self.percentage_difference_weight,
            self.missing_record_weight,
            self.business_criticality_weight,
            self.data_quality_weight,
        )
        if any(not isinstance(value, Decimal) or not value.is_finite() or value < 0 for value in weights):
            raise ValueError("Risk weights must be finite non-negative Decimals.")
        if sum(weights, Decimal("0")) <= 0:
            raise ValueError("Risk weights must have a positive sum.")


def _bounded(value: Decimal) -> Decimal:
    return min(Decimal("100"), max(Decimal("0"), value))


def _risk_level(score: Decimal) -> str:
    if score >= 80:
        return "Critical"
    if score >= 60:
        return "High"
    if score >= 40:
        return "Moderate"
    if score >= 20:
        return "Low"
    return "Minimal"


def assess_risk(
    *,
    absolute_exposure: Decimal | None,
    percentage_difference: Decimal | None,
    missing_record: bool | None,
    business_criticality: Decimal | None,
    data_quality_severity: Decimal | None,
    currency_available: bool = True,
    exposure_reference: Decimal = Decimal("10000"),
    percentage_reference: Decimal = Decimal("50"),
    config: RiskConfig | None = None,
) -> RiskAssessment:
    config = config or RiskConfig()
    if not isinstance(exposure_reference, Decimal) or not exposure_reference.is_finite() or exposure_reference <= 0:
        raise ValueError("exposure_reference must be a positive finite Decimal.")
    if not isinstance(percentage_reference, Decimal) or not percentage_reference.is_finite() or percentage_reference <= 0:
        raise ValueError("percentage_reference must be a positive finite Decimal.")
    normalized = config.normalized_weights()
    reasons: list[str] = []

    raw_factors: dict[str, tuple[bool, Decimal | None, tuple[str, ...]]] = {}

    if absolute_exposure is None or not currency_available:
        raw_factors["financial_exposure"] = (False, None, ("missing_financial_exposure" if absolute_exposure is None else "missing_currency",))
    elif not isinstance(absolute_exposure, Decimal) or not absolute_exposure.is_finite():
        raw_factors["financial_exposure"] = (False, None, ("invalid_financial_exposure",))
    else:
        raw_factors["financial_exposure"] = (True, _bounded(abs(absolute_exposure) / exposure_reference * Decimal("100")), ("financial_exposure_normalized",))

    if percentage_difference is None:
        raw_factors["percentage_difference"] = (False, None, ("missing_percentage_difference",))
    elif not isinstance(percentage_difference, Decimal) or not percentage_difference.is_finite():
        raw_factors["percentage_difference"] = (False, None, ("invalid_percentage_difference",))
    else:
        raw_factors["percentage_difference"] = (True, _bounded(abs(percentage_difference) / percentage_reference * Decimal("100")), ("percentage_difference_normalized",))

    if missing_record is None:
        raw_factors["missing_record"] = (False, None, ("missing_record_status_unknown",))
    else:
        raw_factors["missing_record"] = (True, Decimal("100") if missing_record else Decimal("0"), ("missing_record" if missing_record else "record_present",))

    if business_criticality is None:
        raw_factors["business_criticality"] = (False, None, ("missing_business_criticality",))
    elif not isinstance(business_criticality, Decimal) or not business_criticality.is_finite() or not Decimal("0") <= business_criticality <= Decimal("100"):
        raw_factors["business_criticality"] = (False, None, ("invalid_business_criticality",))
    else:
        raw_factors["business_criticality"] = (True, _bounded(business_criticality), ("business_criticality_normalized",))

    if data_quality_severity is None:
        raw_factors["data_quality"] = (False, None, ("missing_data_quality_severity",))
    elif not isinstance(data_quality_severity, Decimal) or not data_quality_severity.is_finite() or not Decimal("0") <= data_quality_severity <= Decimal("100"):
        raw_factors["data_quality"] = (False, None, ("invalid_data_quality_severity",))
    else:
        raw_factors["data_quality"] = (True, _bounded(data_quality_severity), ("data_quality_severity_normalized",))

    factors: tuple[RiskFactor, ...] = tuple(
        RiskFactor(
            name=name,
            available=available,
            normalized_value=value,
            weight=normalized[name].quantize(Decimal("0.01")),
            contribution=(normalized[name] * value / Decimal("100")).quantize(Decimal("0.01")) if available else None,
            reason_codes=reasons_for_factor,
        )
        for name, (available, value, reasons_for_factor) in raw_factors.items()
    )

    unavailable = [factor for factor in factors if not factor.available]
    if unavailable:
        for factor in unavailable:
            reasons.extend(factor.reason_codes)
        return RiskAssessment(
            risk_score=None,
            risk_level=None,
            status="incomplete",
            factors=factors,
            reason_codes=tuple(dict.fromkeys(reasons)),
            config_version=RISK_CONFIG_VERSION,
        )

    score = sum(
        (factor.contribution or Decimal("0") for factor in factors),
        Decimal("0"),
    ).quantize(Decimal("0.01"))
    score = _bounded(score)
    return RiskAssessment(
        risk_score=score,
        risk_level=_risk_level(score),
        status="complete",
        factors=factors,
        reason_codes=("all_risk_factors_available",),
        config_version=RISK_CONFIG_VERSION,
    )
