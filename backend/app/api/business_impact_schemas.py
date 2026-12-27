from typing import Any

from pydantic import BaseModel, Field


class FinancialEvidenceRequest(BaseModel):
    discrepancy_id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    source_amount: Any | None = None
    target_amount: Any | None = None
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
    business_criticality: Any | None = None
    data_quality_severity: Any | None = None


class BusinessImpactAssessRequest(BaseModel):
    evidence: list[FinancialEvidenceRequest] = Field(min_length=1)


class BusinessImpactReportRequest(BaseModel):
    currency: str
    financial_fields: list[str] = Field(min_length=1)
