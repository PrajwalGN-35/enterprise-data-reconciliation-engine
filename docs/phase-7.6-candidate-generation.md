# Phase 7.6: Candidate Generation

## Behavior

`generate_candidates` keeps normalized exact blocking as its default behavior. It merges exact blocks from the primary field and all configured blocking fields with normalized-prefix fallback candidates. The merged result is deduplicated by `(source_index, target_index)`, so each source/target pair is emitted once.

Exact blocking provenance is retained first. If a prefix block identifies the same target, it does not replace the exact field or exact normalized value provenance. Candidate pairs are ordered by target position and then configured field order.

Prefix fallback is bounded by `fallback_prefix_length` and additionally requires a minimum existing similarity score of `0.90`, except for short equal-length variations with no more than two character mismatches. This controls common-prefix candidate growth while retaining plausible typographical and Unicode variations. The fallback is complementary rather than conditional on the source having no exact candidate. An exact match and a plausible fuzzy/typographical candidate can both reach the existing matcher and ambiguity policy.

Missing and established missing-token values are excluded from exact and prefix indexes. `candidate_limit` is applied after exact/prefix merging and deduplication. This prevents deduplicated pairs from consuming the limit more than once. The reconciliation workflow uses prefix fallback with a three-character prefix and no workflow-level candidate limit.

Numeric-only suffix differences are not added as prefix fallback candidates. Exact normalized numeric/name matches remain handled by exact blocking, while textual typo and Unicode variations retain bounded-prefix recall.

## Compatibility and limitations

The original three-argument call remains supported. Existing exact-only generation remains compatible. Additional fallback candidates may increase the candidate set or trigger the existing ambiguity policy, especially for short names or common prefixes.

Prefix blocking is a retrieval heuristic, not a fuzzy similarity guarantee. It does not add an unrestricted full-table scan to the default candidate generator. The reconciliation workflow separately retains its deliberate full-target fallback for sources that generate zero candidates, preserving recall for unsupported or missing blocking values.

Candidate limits trade recall for bounded output. Callers selecting a limit own and test its recall impact. Prefix length and common-prefix density may materially affect candidate-set size.

## Validation

Focused tests cover exact blocking, exact-plus-fuzzy recall, exact-plus-typo recall, Unicode variations, complementary fields, duplicate targets, missing values, candidate limits, duplicate elimination, and deterministic ordering.

Production workflow tests verify that generated target indices are passed to `match_entities`. A test demonstrates that an exact candidate plus a plausible typo now reaches ambiguity handling instead of silently suppressing the fuzzy candidate.

A reproducible 1,000-record synthetic ground-truth test measures possible comparisons, merged candidate-pair count, reduction percentage, and recall across exact and prefix-variation targets. Runtime is recorded as an operational observation and is not asserted through a machine-speed threshold.
