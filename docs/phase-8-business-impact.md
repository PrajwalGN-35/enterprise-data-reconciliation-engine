# Phase 8 — Business-Impact Reconciliation & Financial Risk Prioritization

## Status

Phase 8 adds an additive, deterministic business-impact analysis layer. It does not modify the Phase 7 reconciliation workflow, matching logic, Phase 7 impact score, existing schemas, or existing report payloads.

## Architecture

`backend/app/services/business_impact/` contains:

- `financial.py` — Decimal parsing, differences, exposure, missing-record exposure, and currency-grouped aggregation
- `severity.py` — configurable severity classification
- `risk.py` — configurable 0–100 risk scoring
- `analytics.py` — severity/risk distributions and source/category summaries
- `reporting.py` — stable filtering, sorting, pagination, and JSON/CSV/XLSX export
- `orchestrator.py` — mapping existing reconciliation/report evidence into business-impact assessments

The additive router is `backend/app/api/business_impact.py` under `/business-impact`.

## Financial evidence contract

The existing `ReconciliationResult` exposes field discrepancies as `source_value`, `target_value`, field name, status, source index, and target index. `CrossSystemRecordReference` supplies system/dataset/record metadata.

It does **not** universally provide currency, transaction identifiers, batch identifiers, business criticality, or refund/reversal semantics. These values must be supplied explicitly for direct assessments or report-based assessment requests.

A discrepancy is considered financial only when its field is declared in `financial_fields` and both amounts can be interpreted as valid finite `Decimal` values.

## Monetary methodology

- All authoritative calculations use `Decimal`.
- The default quantization unit is `0.01`, using `ROUND_HALF_UP`.
- Net difference is `target_minus_source`.
- Gross absolute exposure is `abs(target_minus_source)`.
- Relative difference is `(target - source) / abs(source) * 100`; a zero source denominator returns unavailable rather than infinity or zero.
- Missing amounts, currencies, or invalid values produce incomplete assessments.
- Exposure totals are grouped by normalized currency and are never converted or combined without an explicit future exchange-rate mechanism.
- A canonical `exposure_id` or discrepancy ID prevents repeated exposure rows from double-counting.
- Refund/reversal evidence is represented only when explicitly supplied.

## Severity methodology

Default severity thresholds:

- Critical: absolute exposure >= 10,000 or percentage >= 50%
- High: absolute exposure >= 1,000 or percentage >= 20%; missing records raise to High
- Medium: absolute exposure >= 100 or percentage >= 5%
- Low: small positive exposure
- Informational: no positive exposure or category zero exposure

Severity is separate from risk score and investigation priority. Missing exposure or currency produces `status: incomplete` and no severity level.

## Risk methodology

Default weights:

- Financial exposure: 35%
- Percentage difference: 20%
- Missing record impact: 20%
- Business criticality: 15%
- Data-quality severity: 10%

Weights are validated, normalized to 100, and retained with configuration version `8-risk-1.0`. Each factor contributes `normalized_weight * normalized_factor_value / 100`.

Risk bands:

- 80–100 Critical
- 60–79 High
- 40–59 Moderate
- 20–39 Low
- 0–19 Minimal

Any missing required factor makes the assessment incomplete. Risk score and level are not returned when defensible scoring is unavailable.

## API

- `POST /business-impact/assess` — assess explicit evidence.
- `POST /business-impact/reports/{report_id}/assess` — derive evidence from an existing persisted cross-system report.
- `POST /business-impact/reports/{report_id}/summary` — additive report summary.
- `POST /business-impact/reports/{report_id}/priority` — filtered and paginated priority list.
- `POST /business-impact/reports/{report_id}/export?format=json|csv|xlsx` — priority export.

Report-based assessment requires explicit `currency` and `financial_fields` in the request. This prevents invented currencies or financial semantics.

## Serialization

New APIs expose monetary values as decimal strings. Currency remains a separate field. CSV and Excel exports preserve decimal strings and currency columns. Existing reconciliation and report serializers remain unchanged.

## Persistence

No Phase 8 database models or migrations are required. Assessments are deterministic in-memory calculations. Existing report retrieval is reused as the report-identifier input boundary.

## Testing

The required regression baseline is 510 existing tests. Phase 8 focused tests cover monetary precision, negative/zero/null values, invalid values, missing currency, refunds/reversals, currency separation, duplicate exposure suppression, severity boundaries, missing severity evidence, risk weights, missing risk factors, filtering, sorting, pagination, exports, and API compatibility.

## Known limitations

- No exchange-rate conversion is implemented.
- No live-system integration is claimed.
- Confirmed financial loss requires authoritative evidence outside this reconciliation result and is not inferred.
- Historical trend reporting is omitted because reliable comparable history is not available in the new assessment boundary.
- Report-derived assessments are bounded by metadata present in existing reports; missing metadata remains unavailable.

## Future compatibility

Assessments retain identifiers, currencies, status, explanations, factor contributions, reason codes, and configuration versions for later human-review, AI-explanation, governance, or production-hardening phases.
