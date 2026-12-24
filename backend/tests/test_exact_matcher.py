from dataclasses import asdict

import numpy as np
import pandas as pd
import pytest

from app.services.matching.exact_matcher import match_entities_exact


def test_matches_normalized_composite_key():
    source = [
        {
            "customer_id": " CUST-001 ",
            "email": "Rahul@Example.com",
        }
    ]
    target = [
        {
            "customer_id": "cust-001",
            "email": "rahul@example.com",
        }
    ]

    result = match_entities_exact(
        source, target, ["customer_id", "email"]
    )

    assert len(result) == 1
    assert result[0].status == "matched"
    assert result[0].method == "exact"
    assert result[0].target_index == 0
    assert result[0].confidence == 1.0
    assert result[0].field_scores == {
        "customer_id": 1.0,
        "email": 1.0,
    }
    assert result[0].reason is None
    assert [
        evidence.outcome
        for evidence in result[0].explanation.field_evidence
    ] == ["exact", "exact"]
    assert result[0].explanation.decision.decision == "matched"
    assert result[0].explanation.decision.rule == "exact_composite_key_match"
    assert result[0].explanation.decision.comparable_field_count == 2


def test_requires_every_composite_key_field_to_match():
    source = [{"customer_id": "CUST-001", "email": "a@example.com"}]
    target = [{"customer_id": "CUST-001", "email": "b@example.com"}]

    result = match_entities_exact(
        source, target, ["customer_id", "email"]
    )

    assert result[0].status == "no_match"
    assert result[0].reason == "no_exact_match"
    assert result[0].target_index is None
    evidence = result[0].explanation.field_evidence
    assert [item.field for item in evidence] == [
        "customer_id",
        "email",
    ]
    assert [item.outcome for item in evidence] == [
        "exact",
        "conflict",
    ]
    assert result[0].explanation.decision.rule == "no_exact_match"


@pytest.mark.parametrize(
    ("source_missing", "target_missing"),
    [
        (None, pd.NA),
        (pd.NA, pd.NA),
        (pd.NaT, np.datetime64("NaT", "ns")),
        (float("nan"), None),
        ("", " "),
        ("NA", "N/A"),
        ("null", "None"),
    ],
)
def test_missing_composite_key_value_never_matches(
    source_missing,
    target_missing,
):
    source = [{"customer_id": "CUST-001", "email": source_missing}]
    target = [{"customer_id": "CUST-001", "email": target_missing}]

    result = match_entities_exact(
        source, target, ["customer_id", "email"]
    )

    assert result[0].status == "no_match"
    assert result[0].reason == "missing_matching_value"
    assert result[0].target_index is None
    field_evidence = result[0].explanation.field_evidence[-1]
    assert field_evidence.outcome == "missing"
    assert field_evidence.comparable is False
    assert field_evidence.score is None
    assert field_evidence.contribution is None
    assert result[0].explanation.decision.rule == (
        "missing_matching_value"
    )


def test_reports_duplicate_source_keys_for_review():
    source = [
        {"id": "A-1", "email": "a@example.com"},
        {"id": "a-1", "email": "A@example.com"},
    ]
    target = [{"id": "A-1", "email": "a@example.com"}]

    result = match_entities_exact(source, target, ["id", "email"])

    assert len(result) == 2
    assert all(item.status == "review_required" for item in result)
    assert all(item.reason == "duplicate_source_key" for item in result)
    assert all(item.target_index is None for item in result)
    assert all(
        item.explanation.decision.rule == "duplicate_source_key"
        for item in result
    )


def test_reports_duplicate_target_keys_for_review():
    source = [{"id": "A-1", "email": "a@example.com"}]
    target = [
        {"id": "A-1", "email": "a@example.com"},
        {"id": "a-1", "email": "A@example.com"},
    ]

    result = match_entities_exact(source, target, ["id", "email"])

    assert result[0].status == "review_required"
    assert result[0].reason == "duplicate_target_key"
    assert result[0].target_index is None
    assert result[0].explanation.decision.rule == "duplicate_target_key"


def test_matches_independent_records_one_to_one():
    source = [
        {"id": "A-1", "email": "a@example.com"},
        {"id": "B-2", "email": "b@example.com"},
    ]
    target = [
        {"id": "B-2", "email": "b@example.com"},
        {"id": "A-1", "email": "a@example.com"},
    ]

    result = match_entities_exact(source, target, ["id", "email"])

    assert [item.target_index for item in result] == [1, 0]
    assert all(item.status == "matched" for item in result)
    assert len({item.target_index for item in result}) == len(result)


def test_unmatched_source_does_not_consume_target():
    source = [
        {"id": "UNKNOWN", "email": "unknown@example.com"},
        {"id": "A-1", "email": "a@example.com"},
    ]
    target = [{"id": "A-1", "email": "a@example.com"}]

    result = match_entities_exact(source, target, ["id", "email"])

    assert result[0].status == "no_match"
    assert result[1].status == "matched"
    assert result[1].target_index == 0


def test_empty_source_returns_empty_results():
    assert match_entities_exact(
        [], [{"id": "A-1"}], ["id"]
    ) == []


def test_empty_target_returns_no_matches():
    result = match_entities_exact([{"id": "A-1"}], [], ["id"])

    assert len(result) == 1
    assert result[0].status == "no_match"
    assert result[0].reason == "no_exact_match"
    assert result[0].explanation.decision.rule == "no_exact_match"


def test_empty_target_dataset_has_accurate_no_match_explanation():
    result = match_entities_exact(
        [{"id": "A-1", "email": "a@example.com"}],
        [],
        ["id", "email"],
    )

    assert len(result) == 1
    assert result[0].status == "no_match"
    assert result[0].reason == "no_exact_match"
    assert result[0].target_index is None
    assert [item.field for item in result[0].explanation.field_evidence] == [
        "id",
        "email",
    ]
    assert result[0].explanation.decision.rule == "no_exact_match"
    assert result[0].explanation.decision.summary == (
        "No target records are available for comparison."
    )

@pytest.mark.parametrize("fields", [[], [" "], ["id", ""]])
def test_rejects_invalid_matching_fields(fields):
    with pytest.raises(ValueError):
        match_entities_exact([{"id": "A-1"}], [], fields)


def test_rejects_duplicate_matching_fields():
    with pytest.raises(ValueError, match="must not contain duplicates"):
        match_entities_exact(
            [{"id": "A-1"}], [{"id": "A-1"}], ["id", "id"]
        )


def test_missing_record_field_is_not_an_exact_match():
    result = match_entities_exact(
        [{"id": "A-1"}],
        [{"other_id": "A-1"}],
        ["id"],
    )

    assert result[0].status == "no_match"
    assert result[0].reason == "no_exact_match"


def test_numeric_and_string_keys_follow_existing_normalization():
    result = match_entities_exact(
        [{"id": 123}],
        [{"id": "123"}],
        ["id"],
    )

    assert result[0].status == "matched"
    assert result[0].target_index == 0


def test_exact_explanation_serializes_without_raw_values():
    source_value = "source-secret@example.com"
    target_value = "target-secret@example.com"

    result = match_entities_exact(
        [{"email": source_value}],
        [{"email": target_value}],
        ["email"],
    )[0]

    serialized = repr(asdict(result.explanation))

    assert source_value not in serialized
    assert target_value not in serialized


def test_entity_match_without_explanation_remains_compatible():
    from app.services.matching.models import EntityMatch

    result = EntityMatch(
        source_index=0,
        target_index=None,
        status="no_match",
        confidence=0.0,
        method="exact",
    )

    assert result.explanation is None


def test_no_exact_match_evidence_is_stable_under_target_reversal():
    source = [{"id": "Z", "email": "a@example.com"}]
    targets = [
        {"id": "z", "email": "b@example.com"},
        {"id": "X", "email": "a@example.com"},
    ]

    forward = match_entities_exact(source, targets, ["id", "email"])[0]
    reversed_result = match_entities_exact(
        source,
        list(reversed(targets)),
        ["id", "email"],
    )[0]

    assert [
        (item.field, item.outcome)
        for item in forward.explanation.field_evidence
    ] == [
        (item.field, item.outcome)
        for item in reversed_result.explanation.field_evidence
    ]


def test_no_match_explains_all_composite_key_fields():
    source = [{"id": "A-1", "email": "a@example.com", "region": "north"}]
    target = [{"id": "A-1", "email": "b@example.com", "region": "south"}]

    result = match_entities_exact(
        source, target, ["id", "email", "region"]
    )[0]

    evidence = result.explanation.field_evidence

    assert [item.field for item in evidence] == [
        "id",
        "email",
        "region",
    ]
    assert [item.outcome for item in evidence] == [
        "exact",
        "conflict",
        "conflict",
    ]
    assert result.status == "no_match"
    assert result.explanation.decision.rule == "no_exact_match"


def test_missing_key_explains_fields_after_the_missing_value():
    source = [{"id": "A-1", "email": None, "region": "north"}]
    target = [{"id": "A-1", "email": "a@example.com", "region": "north"}]

    result = match_entities_exact(
        source, target, ["id", "email", "region"]
    )[0]

    evidence = result.explanation.field_evidence

    assert [item.field for item in evidence] == [
        "id",
        "email",
        "region",
    ]
    assert [item.outcome for item in evidence] == [
        "exact",
        "missing",
        "exact",
    ]
    assert evidence[1].comparable is False
    assert evidence[1].score is None
    assert evidence[1].contribution is None
    assert result.explanation.decision.rule == "missing_matching_value"


def test_duplicate_source_key_retains_composite_key_evidence():
    source = [
        {"id": "A-1", "email": "a@example.com"},
        {"id": "a-1", "email": "A@example.com"},
    ]
    target = [{"id": "A-1", "email": "a@example.com"}]

    results = match_entities_exact(source, target, ["id", "email"])

    for result in results:
        evidence = result.explanation.field_evidence
        assert [item.field for item in evidence] == ["id", "email"]
        assert [item.outcome for item in evidence] == ["exact", "exact"]
        assert result.explanation.decision.rule == "duplicate_source_key"


def test_duplicate_target_key_retains_source_key_evidence():
    source = [{"id": "A-1", "email": "a@example.com"}]
    target = [
        {"id": "A-1", "email": "a@example.com"},
        {"id": "a-1", "email": "A@example.com"},
    ]

    result = match_entities_exact(source, target, ["id", "email"])[0]

    evidence = result.explanation.field_evidence
    assert [item.field for item in evidence] == ["id", "email"]
    assert [item.outcome for item in evidence] == ["exact", "exact"]
    assert result.explanation.decision.rule == "duplicate_target_key"
