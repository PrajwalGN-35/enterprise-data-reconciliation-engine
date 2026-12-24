# Phase 7.2: Deterministic Exact Entity Matching

## Objective

The project has two intentionally separate exact-matching representations:

1. `match_entities_exact()` is a standalone deterministic composite-key matcher.
2. `match_entities()` is the production entity-resolution matcher used by the reconciliation orchestrator and cross-system adapter.

The dedicated service does not replace or call the production matcher. The orchestrator continues to call `match_entities()`.

## Dedicated exact matcher responsibilities

`match_entities_exact()` in `backend/app/services/matching/exact_matcher.py`:

- Requires every configured composite-key field to contain a comparable normalized value.
- Requires every configured field to match the target key exactly after normalization.
- Uses normalized case-folding, whitespace handling, Unicode normalization, and existing missing-value detection.
- Returns `method="exact"` and confidence `1.0` for a complete exact composite-key match.
- Returns `missing_matching_value` when a source composite-key field is missing.
- Returns `no_exact_match` when no target has the complete composite key.
- Returns `duplicate_source_key` or `duplicate_target_key` for duplicate keys instead of choosing arbitrarily.
- Prevents duplicate target assignment.
- Emits privacy-safe structured field and decision evidence.

This service is suitable for callers that need strict all-fields-complete composite-key behavior. It is not invoked by `run_reconciliation_workflow()`.

## Production entity matcher responsibilities

`match_entities()` in `backend/app/services/matching/entity_matcher.py` is the active production implementation. It:

- Receives candidate target indices produced by candidate generation.
- Normalizes and compares each configured field.
- Gives exact normalized fields a score of `1.0`.
- Excludes missing values from the comparable-field average.
- Calculates aggregate confidence from populated comparable fields.
- Uses high-confidence, review, ambiguity, and no-match thresholds.
- Detects competing candidates before assigning a target.
- Prevents a target from being assigned more than once.

A normalized exact match among populated fields is therefore classified in the production path as a high-confidence `matched` result. The production method remains `"fuzzy"` because the production function owns both exact scoring and fuzzy scoring.

## Actual production execution path

```text
Reconciliation request or CrossSystemDataset
→ DataFrame and schema normalization
→ candidate generation
→ match_entities()
→ exact/partial/conflict field scoring
→ confidence evaluation
→ ambiguity evaluation
→ target uniqueness enforcement
→ reconciliation and impact analysis
```

The reconciliation orchestrator calls `match_entities()` directly. It does not call `match_entities_exact()`.

## Composite-key semantics

The dedicated exact matcher implements strict composite-key equality: every configured field must exist and normalize to the target's corresponding field.

The production matcher implements field-by-field comparable scoring. With a missing field on one side, missing evidence is excluded from the average and other populated fields may still establish a match. This is intentional because the production matcher is also responsible for fuzzy matching and incomplete-record resolution.

These differences are not complete matcher equivalence:

- Dedicated exact: missing key field means `missing_matching_value`.
- Production: missing field is non-comparable; remaining populated fields continue through existing thresholds.
- Dedicated exact: duplicate source key means both sources require review.
- Production: source-order greedy matching first assigns the target, then prevents the later source from reusing it.
- Dedicated exact: duplicate target normalized key means `duplicate_target_key` review.
- Production: duplicate target candidates are ranked and resolved through existing ambiguity-margin policy.

## Duplicate sources and targets

Production source records are processed in source order. A matched or ordinary review-required result reserves its selected target. Duplicate source records cannot assign the same target twice. Ambiguity results have no target assignment and do not reserve a candidate.

Duplicate normalized target candidates produce close or identical scores. Existing ambiguity handling marks the source `review_required` with `ambiguous_candidates` unless a candidate is clearly separated.

## Exact/fuzzy interaction

Candidate generation may merge exact and prefix candidates. Every merged candidate reaches `match_entities()`. Exact candidates retain full field scores where applicable. Plausible fuzzy candidates remain available and can trigger ambiguity when candidate scores are close.

## Architectural decision

The dedicated exact matcher remains standalone and is preserved for deterministic composite-key use cases. It is not integrated into the orchestrator because sequential execution would duplicate matching, assignment, confidence, and ambiguity logic and could alter established API contracts and target-uniqueness behavior.

The production workflow already implements normalized exact scoring for populated fields while preserving the broader fuzzy and candidate-restricted behavior required by reconciliation.

## Validation

Integration tests verify production-path normalized composite matches, exact confidence, duplicate source and target behavior, missing composite fields, exact/fuzzy candidate interaction, target uniqueness, and cross-system reconciliation. Dedicated exact-matcher tests remain responsible for strict duplicate-key and complete-composite-key semantics.
