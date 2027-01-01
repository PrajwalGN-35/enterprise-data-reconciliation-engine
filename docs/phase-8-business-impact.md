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

The required regression baseline is 510 existing tests. Phase 8 focused tests cover monetary precision, negative/zero/null values, invalid values, missing currency, refunds/reversals, currency separation, duplicate exposure suppression, unknown reconciliation statuses, missing-source and missing-target mapping, severity boundaries, missing severity evidence, risk weights, missing risk factors, filtering, sorting, pagination, exports, and API compatibility.

## Known limitations

- No exchange-rate conversion is implemented.
- No live-system integration is claimed.
- Confirmed financial loss requires authoritative evidence outside this reconciliation result and is not inferred.
- Historical trend reporting is omitted because reliable comparable history is not available in the new assessment boundary.
- Report-derived assessments are bounded by metadata present in existing reports; missing metadata remains unavailable.

## Future compatibility

Assessments retain identifiers, currencies, status, explanations, factor contributions, reason codes, and configuration versions for later human-review, AI-explanation, governance, or production-hardening phases.

## Currency Contract

- Currency validation is syntactic: present values must be three ASCII alphabetic characters. Lowercase and surrounding whitespace are normalized to uppercase. Known ISO 4217 membership is not enforced, so unknown three-letter identifiers such as `ZZZ` remain representable rather than inventing a restrictive allowlist.

## Canonical Exposure Semantics

- Transaction IDs are metadata only. Two discrepancies with the same transaction ID but different discrepancy IDs remain separate exposures.
- An explicit `duplicate_exposure_id` is the only supplied value that marks multiple discrepancies as the same exposure.
- If no explicit duplicate ID exists, the discrepancy ID is the canonical exposure ID.
- Deduplication keys include currency, so identical IDs in INR and USD remain separate exposures.

## Persisted reconciliation report mapping

- Authoritative reconciliation statuses are `matched`, `discrepancy`, `missing_target`, and `review_required`.
- `missing_target` creates one incomplete evidence item per configured financial field and is never processed again as a discrepancy item.
- A synthetic or unsupported `missing_source` status is rejected explicitly; the original reconciliation engine does not generate it.
- Unknown reconciliation statuses are rejected instead of silently producing partial assessments.
- Complete outcomes create one evidence item per selected financial field discrepancy.
- Transaction IDs come from source record references and remain metadata; report IDs and discrepancy IDs remain traceable.

## Analytics semantics

- `impacted_discrepancy_count` is the count of unique discrepancy IDs in the assessment set.
- Confirmed financial totals include only complete, currency-bearing, deduplicated exposures.
- Incomplete assessments remain visible in severity/risk distributions and the incomplete count.
- Duplicate exposure counts include only repeated complete canonical `(currency, exposure_id)` keys.
- Empty CSV exports contain stable header fields rather than an empty byte response.
- Empty XLSX exports include stable assessment column headers.

- Persisted assessments retain report ID, source transaction ID, target transaction ID, and batch ID when explicitly available.

## Changes from Phase 7

- Missing-source or missing-target flags force an incomplete financial assessment, even if contradictory amount values are supplied; such values are not treated as a confirmed complete calculation.
- Pandas and NumPy scalar missing values are treated as missing financial evidence.
- Persisted `missing_target` outcomes preserve an available source amount as unmatched evidence and remain incomplete.
- Persisted `missing_target` status is authoritative even when target-reference metadata is inconsistent.
- Only persisted `discrepancy` outcomes create discrepancy evidence; embedded discrepancy lists on `matched` or `review_required` outcomes are ignored.

## Phase 8 Contract

- Persisted report `outcomes` must be a list, outcomes and reconciliation containers must be mappings, references must be mappings or null, and discrepancies must be a list.
- Direct evidence boolean flags must be real booleans; arbitrary truthy strings or numbers are rejected.
- CSV, JSON, and XLSX exports include reconciled value, potential exposure, exposure ID, severity/risk configuration versions, explanations, and reason codes in addition to existing summary fields.
- Discrepancy IDs and field names are stripped of surrounding whitespace; whitespace-only IDs or fields are rejected.
- Persisted discrepancy entries must be mappings with non-empty field names; malformed entries are rejected rather than ignored.

- Monetary strings accept ungrouped decimals and correctly grouped thousands separators such as `1,234.56`; malformed groups such as `1,2`, `1,2,3`, or `12,34,567` are rejected.
- Direct evidence fields and persisted-report field names use the same trim-and-lowercase canonical normalization.
