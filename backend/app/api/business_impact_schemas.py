from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.services.business_impact.models import normalize_field_name


class FinancialEvidenceRequest(BaseModel):
    discrepancy_id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    source_amount: Any | None = None
    target_amount: Any | None = None
    currency: Any | None = None
    transaction_id: str | None = None
    batch_id: str | None = None
    report_id: str | None = None
    target_transaction_id: str | None = None
    category: str = "unclassified"
    source_system: str | None = None
    target_system: str | None = None
    missing_source_record: bool = False
    missing_target_record: bool = False
    duplicate_exposure_id: str | None = None
    reversal: bool = False
    refund: bool = False
    business_criticality: Any | None = None
    data_quality_severity: Any | None = None

    @field_validator("discrepancy_id")
    @classmethod
    def normalize_discrepancy_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("value must not be whitespace-only")
        return normalized

    @field_validator("field")
    @classmethod
    def normalize_field(cls, value: str) -> str:
        return normalize_field_name(value)

    @field_validator("duplicate_exposure_id")
    @classmethod
    def normalize_duplicate_exposure_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("duplicate_exposure_id must not be whitespace-only")
        return normalized


class BusinessImpactAssessRequest(BaseModel):
    evidence: list[FinancialEvidenceRequest] = Field(min_length=1)


class BusinessImpactReportRequest(BaseModel):
    currency: str
    financial_fields: list[str] = Field(min_length=1)

    @field_validator("financial_fields")
    @classmethod
    def normalize_financial_fields(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            field = normalize_field_name(value)
            if field not in normalized:
                normalized.append(field)
        return normalized
