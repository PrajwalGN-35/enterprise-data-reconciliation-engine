from __future__ import annotations

from decimal import Decimal, DecimalException, InvalidOperation, ROUND_HALF_UP
from math import isfinite
from typing import Iterable
import re

from .models import FinancialEvidence, FinancialImpact, FinancialImpactSummary

try:
    import pandas as pd
except ImportError:
    pd = None


DEFAULT_QUANTUM = Decimal("0.01")


_MONEY_TEXT_PATTERN = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$"
)
_GROUPED_MONEY_PATTERN = re.compile(
    r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$"
)


def _normalize_money_text(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError("amount is missing.")

    if "," in text:
        if not _GROUPED_MONEY_PATTERN.fullmatch(text):
            raise ValueError("amount contains malformed comma grouping.")
        text = text.replace(",", "")
    elif not _MONEY_TEXT_PATTERN.fullmatch(text):
        raise ValueError("amount is not a valid monetary value.")

    return text


def parse_decimal(value: object, *, field_name: str = "amount") -> Decimal:
    if value is None:
        raise ValueError(f"{field_name} is missing.")
    if isinstance(value, str) and not value.strip():
        raise ValueError(f"{field_name} is missing.")

    if pd is not None and not isinstance(value, (str, bytes)):
        missing_value = False
        try:
            missing = pd.isna(value)
            if not hasattr(missing, "__len__"):
                missing_value = bool(missing)
        except (TypeError, ValueError):
            missing_value = False
        if missing_value:
            raise ValueError(f"{field_name} is missing.")

    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a Decimal-compatible value, not a boolean.")
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError(f"{field_name} must be finite.")
    if isinstance(value, str):
        text = _normalize_money_text(value)
        try:
            parsed = Decimal(text)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"{field_name} is not a valid monetary value.") from exc
    elif isinstance(value, Decimal):
        parsed = value
    else:
        try:
            parsed = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, AttributeError) as exc:
            raise ValueError(f"{field_name} is not a valid monetary value.") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field_name} must be finite.")
    return parsed


def quantize_money(value: Decimal, quantum: Decimal = DEFAULT_QUANTUM) -> Decimal:
    if not isinstance(quantum, Decimal) or not quantum.is_finite() or quantum <= 0:
        raise ValueError("quantum must be a positive finite Decimal.")
    try:
        return value.quantize(quantum, rounding=ROUND_HALF_UP)
    except DecimalException as exc:
        raise ValueError("Monetary value cannot be safely quantized.") from exc


def absolute_financial_difference(source_amount: Decimal, target_amount: Decimal) -> Decimal:
    return abs(target_amount - source_amount)


def relative_financial_difference(source_amount: Decimal, target_amount: Decimal) -> Decimal | None:
    if source_amount == 0:
        return None
    return ((target_amount - source_amount) / abs(source_amount)) * Decimal("100")


def normalize_currency(currency: object) -> str | None:
    if currency is None:
        return None
    if not isinstance(currency, str):
        raise ValueError("currency must be a three-letter currency code.")
    normalized = currency.strip().upper()
    if not normalized:
        return None
    if len(normalized) != 3 or not normalized.isascii() or not normalized.isalpha():
        raise ValueError("currency must be a three-letter currency code.")
    return normalized


def calculate_financial_impact(
    evidence: FinancialEvidence,
    *,
    quantum: Decimal = DEFAULT_QUANTUM,
) -> FinancialImpact:
    currency = normalize_currency(evidence.currency)
    reasons: list[str] = []

    if evidence.source_amount is None or evidence.target_amount is None:
        reasons.append("missing_amount")
    if evidence.missing_source_record:
        reasons.append("missing_source_record")
    if evidence.missing_target_record:
        reasons.append("missing_target_record")
    if currency is None:
        reasons.append("missing_currency")

    if currency is None:
        return FinancialImpact(
            discrepancy_id=evidence.discrepancy_id,
            status="incomplete",
            currency=None,
            net_difference=None,
            gross_absolute_exposure=None,
            percentage_difference=None,
            unmatched_financial_value=None,
            reconciled_financial_value=None,
            potential_financial_exposure=None,
            difference_basis="target_minus_source",
            reason_codes=tuple(dict.fromkeys(reasons)),
            transaction_id=evidence.transaction_id,
            batch_id=evidence.batch_id,
            exposure_id=evidence.duplicate_exposure_id or evidence.discrepancy_id,
        )

    if evidence.source_amount is None or evidence.target_amount is None:
        unmatched = evidence.source_amount if evidence.source_amount is not None else evidence.target_amount
        unmatched_value = quantize_money(abs(unmatched), quantum) if unmatched is not None else None
        return FinancialImpact(
            discrepancy_id=evidence.discrepancy_id,
            status="incomplete",
            currency=currency,
            net_difference=None,
            gross_absolute_exposure=unmatched_value,
            percentage_difference=None,
            unmatched_financial_value=unmatched_value,
            reconciled_financial_value=Decimal("0.00"),
            potential_financial_exposure=unmatched_value,
            difference_basis="target_minus_source",
            reason_codes=tuple(dict.fromkeys(reasons)),
            transaction_id=evidence.transaction_id,
            batch_id=evidence.batch_id,
            exposure_id=evidence.duplicate_exposure_id or evidence.discrepancy_id,
        )

    if evidence.missing_source_record or evidence.missing_target_record:
        unmatched = None
        if evidence.missing_source_record and not evidence.missing_target_record:
            unmatched = evidence.target_amount
        elif evidence.missing_target_record and not evidence.missing_source_record:
            unmatched = evidence.source_amount

        unmatched_value = quantize_money(abs(unmatched), quantum) if unmatched is not None else None
        return FinancialImpact(
            discrepancy_id=evidence.discrepancy_id,
            status="incomplete",
            currency=currency,
            net_difference=None,
            gross_absolute_exposure=unmatched_value,
            percentage_difference=None,
            unmatched_financial_value=unmatched_value,
            reconciled_financial_value=Decimal("0.00"),
            potential_financial_exposure=unmatched_value,
            difference_basis="target_minus_source",
            reason_codes=tuple(dict.fromkeys(reasons)),
            transaction_id=evidence.transaction_id,
            batch_id=evidence.batch_id,
            exposure_id=evidence.duplicate_exposure_id or evidence.discrepancy_id,
        )

    net = quantize_money(evidence.target_amount - evidence.source_amount, quantum)
    gross = quantize_money(abs(net), quantum)
    percentage = relative_financial_difference(evidence.source_amount, evidence.target_amount)
    if percentage is not None:
        percentage = quantize_money(percentage, Decimal("0.01"))

    if evidence.refund or evidence.reversal:
        reasons.append("refund_or_reversal_explicit")

    if net == 0:
        reasons.append("net_difference_zero")
        reconciled = quantize_money(abs(evidence.source_amount), quantum)
        unmatched = quantize_money(Decimal("0"), quantum)
    else:
        reconciled = quantize_money(Decimal("0"), quantum)
        unmatched = gross

    potential = gross

    return FinancialImpact(
        discrepancy_id=evidence.discrepancy_id,
        status="complete",
        currency=currency,
        net_difference=net,
        gross_absolute_exposure=gross,
        percentage_difference=percentage,
        unmatched_financial_value=unmatched,
        reconciled_financial_value=reconciled,
        potential_financial_exposure=potential,
        difference_basis="target_minus_source",
        reason_codes=tuple(dict.fromkeys(reasons or ("observed_difference",))),
        transaction_id=evidence.transaction_id,
        batch_id=evidence.batch_id,
        exposure_id=evidence.duplicate_exposure_id or evidence.discrepancy_id,
    )


def summarize_financial_impacts(
    impacts: Iterable[FinancialImpact],
) -> FinancialImpactSummary:
    impact_items = list(impacts)
    exposure: dict[str, dict[str, Decimal | int | None]] = {}
    seen_exposures: set[tuple[str, str]] = set()
    duplicate_exposure_count = 0
    impacted_ids: set[str] = set()
    impacted_transactions: set[str] = set()
    incomplete = False
    reasons: set[str] = set()

    for impact in impact_items:
        if impact.status != "complete":
            incomplete = True
            reasons.update(impact.reason_codes)
            continue
        if impact.currency is None:
            incomplete = True
            reasons.add("missing_currency")
            continue

        exposure_key = (
            impact.currency,
            impact.exposure_id or impact.discrepancy_id,
        )
        if exposure_key in seen_exposures:
            duplicate_exposure_count += 1
            reasons.add("duplicate_exposure_suppressed")
            continue
        seen_exposures.add(exposure_key)

        bucket = exposure.setdefault(
            impact.currency,
            {
                "gross_absolute_exposure": Decimal("0.00"),
                "net_financial_difference": Decimal("0.00"),
                "unmatched_financial_value": Decimal("0.00"),
                "potential_financial_exposure": Decimal("0.00"),
                "count": 0,
            },
        )
        for source_key, target_key in (
            (impact.gross_absolute_exposure, "gross_absolute_exposure"),
            (impact.net_difference, "net_financial_difference"),
            (impact.unmatched_financial_value, "unmatched_financial_value"),
            (impact.potential_financial_exposure, "potential_financial_exposure"),
        ):
            if source_key is not None:
                bucket[target_key] = bucket[target_key] + source_key
        bucket["count"] = int(bucket["count"]) + 1
        impacted_ids.add(impact.discrepancy_id)
        if impact.transaction_id:
            impacted_transactions.add(impact.transaction_id)

    return FinancialImpactSummary(
        currency_exposure=exposure,
        impacted_discrepancy_count=len(impacted_ids),
        impacted_transaction_count=len(impacted_transactions),
        duplicate_exposure_count=duplicate_exposure_count,
        status="incomplete" if incomplete else "complete",
        reason_codes=tuple(sorted(reasons)),
    )
