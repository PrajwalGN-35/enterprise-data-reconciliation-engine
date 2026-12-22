import numpy as np
import pandas as pd
import pytest

from app.services.matching.candidate_generator import (
    generate_candidates,
)


def test_candidate_generation():
    source = [
        {"customer_id": "C001"},
        {"customer_id": "C002"},
    ]

    target = [
        {"customer_id": "c001"},
        {"customer_id": "C003"},
    ]

    candidates = generate_candidates(
        source,
        target,
        "customer_id",
    )

    assert len(candidates) == 1
    assert candidates[0].source_index == 0
    assert candidates[0].target_index == 0


def test_candidate_generation_excludes_missing_values():
    source = [
        {"email": None},
        {"email": "rahul@gmail.com"},
    ]

    target = [
        {"email": None},
        {"email": "RAHUL@GMAIL.COM"},
    ]

    candidates = generate_candidates(
        source,
        target,
        "email",
    )

    assert len(candidates) == 1


@pytest.mark.parametrize(
    ("source_missing", "target_missing"),
    [
        (None, pd.NA),
        (pd.NA, pd.NA),
        (pd.NaT, np.datetime64("NaT", "ns")),
        (float("nan"), None),
    ],
)
def test_candidate_generation_excludes_all_missing_representations(
    source_missing,
    target_missing,
):
    candidates = generate_candidates(
        [{"customer_id": source_missing}],
        [{"customer_id": target_missing}],
        "customer_id",
    )

    assert candidates == []


def test_duplicate_target_values_produce_multiple_candidates():
    source = [
        {"name": "Rahul Kumar"},
    ]

    target = [
        {"name": "rahul kumar"},
        {"name": "RAHUL KUMAR"},
    ]

    candidates = generate_candidates(
        source,
        target,
        "name",
    )

    assert len(candidates) == 2


def test_complementary_blocking_fields_are_deduplicated_and_ordered():
    candidates = generate_candidates(
        [{"customer_id": "C001", "email": "person@example.com"}],
        [
            {"customer_id": "c001", "email": "other@example.com"},
            {"customer_id": "c002", "email": "PERSON@EXAMPLE.COM"},
        ],
        "customer_id",
        blocking_fields=["email"],
    )

    assert [(item.target_index, item.field) for item in candidates] == [
        (0, "customer_id"),
        (1, "email"),
    ]


def test_candidates_found_by_multiple_blocks_are_emitted_once():
    candidates = generate_candidates(
        [{"customer_id": "C001", "email": "person@example.com"}],
        [{"customer_id": "c001", "email": "PERSON@EXAMPLE.COM"}],
        "customer_id",
        blocking_fields=["email"],
    )

    assert len(candidates) == 1
    assert candidates[0].field == "customer_id"


def test_prefix_fallback_retrieves_typo_tolerant_candidates():
    candidates = generate_candidates(
        [{"name": "Rahul Kumar"}],
        [{"name": "Rahul Kumer"}],
        "name",
        fallback_prefix_length=3,
    )

    assert [(item.source_index, item.target_index) for item in candidates] == [
        (0, 0),
    ]


def test_prefix_fallback_does_not_use_missing_values_or_mutate_inputs():
    source = [{"name": None}]
    target = [{"name": None}, {"name": "Rahul Kumar"}]

    assert generate_candidates(source, target, "name") == []
    assert source == [{"name": None}]
    assert target == [{"name": None}, {"name": "Rahul Kumar"}]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"fallback_prefix_length": 0},
        {"candidate_limit": 0},
        {"blocking_fields": [""]},
    ],
)
def test_invalid_candidate_configuration_is_rejected(kwargs):
    with pytest.raises(ValueError):
        generate_candidates([{"name": "Rahul"}], [{"name": "Rahul"}], "name", **kwargs)


def test_exact_candidate_does_not_suppress_typo_candidate():
    candidates = generate_candidates(
        [{"name": "Rahul Kumar"}],
        [{"name": "Rahul Kumar"}, {"name": "Rahul Kumer"}],
        "name",
        fallback_prefix_length=3,
    )

    assert [(item.target_index, item.field) for item in candidates] == [
        (0, "name"),
        (1, "name"),
    ]


def test_exact_candidate_does_not_suppress_unicode_variation():
    candidates = generate_candidates(
        [{"name": "Jose Alvarez"}],
        [{"name": "Jose Alvarez"}, {"name": "José Álvarez"}],
        "name",
        fallback_prefix_length=3,
    )

    assert [item.target_index for item in candidates] == [0, 1]


def test_exact_and_prefix_blocking_same_target_preserves_exact_provenance():
    candidates = generate_candidates(
        [{"name": "Rahul Kumar"}],
        [{"name": "RAHUL KUMAR"}],
        "name",
        fallback_prefix_length=3,
    )

    assert len(candidates) == 1
    assert candidates[0].field == "name"


def test_prefix_variation_is_retrieved_when_exact_hit_exists_elsewhere():
    candidates = generate_candidates(
        [{"name": "Christopher Smith"}],
        [
            {"name": "Christopher Smith"},
            {"name": "Christoper Smith"},
        ],
        "name",
        fallback_prefix_length=3,
    )

    assert [item.target_index for item in candidates] == [0, 1]


def test_candidate_limit_is_applied_after_merging_and_deduplication():
    candidates = generate_candidates(
        [{"name": "Rahul Kumar"}],
        [
            {"name": "Rahul Kumar"},
            {"name": "Rahul Kumer"},
            {"name": "RAHUL KUMAR"},
        ],
        "name",
        fallback_prefix_length=3,
        candidate_limit=2,
    )

    assert [item.target_index for item in candidates] == [0, 1]
    assert len({item.target_index for item in candidates}) == len(candidates)


def test_common_prefix_candidate_set_is_deterministic():
    source = [{"name": "Alpha Customer"}]
    target = [{"name": "Alpha Client"}, {"name": "Alpha Customer"}]

    first = generate_candidates(
        source,
        target,
        "name",
        fallback_prefix_length=3,
    )
    second = generate_candidates(
        list(reversed(source)),
        list(reversed(target)),
        "name",
        fallback_prefix_length=3,
    )

    assert [(item.source_index, item.target_index) for item in first] == [
        (0, 1),
    ]
    assert [(item.source_index, item.target_index) for item in second] == [
        (0, 0),
    ]


def test_case_whitespace_and_unicode_candidates_use_normalized_blocks():
    candidates = generate_candidates(
        [{"name": "  ALPHA   Cliente  "}],
        [{"name": "alpha cliente"}, {"name": "Álpha cliente"}],
        "name",
        fallback_prefix_length=3,
    )

    assert [item.target_index for item in candidates] == [0]


def test_duplicate_source_records_generate_independent_candidate_entries():
    candidates = generate_candidates(
        [{"name": "Rahul Kumar"}, {"name": "RAHUL KUMAR"}],
        [{"name": "Rahul Kumar"}, {"name": "Rahul Kumer"}],
        "name",
        fallback_prefix_length=3,
    )

    assert [(item.source_index, item.target_index) for item in candidates] == [
        (0, 0),
        (0, 1),
        (1, 0),
        (1, 1),
    ]


def test_1000_record_ground_truth_candidate_recall_and_reduction():
    source = []
    target = []
    ground_truth_positions = {}

    for index in range(1000):
        letter = chr(ord("A") + (index % 26))
        source_name = f"{letter}-{index:04d}"
        source.append({"name": source_name})

    for target_position, source_index in enumerate(reversed(range(1000))):
        letter = chr(ord("A") + (source_index % 26))
        if source_index % 2:
            target_name = f"{letter}-{source_index:04d}"[:-1] + "q"
        else:
            target_name = f"{letter}-{source_index:04d}"
        target.append({"name": target_name})
        ground_truth_positions[source_index] = target_position

    candidates = generate_candidates(
        source,
        target,
        "name",
        fallback_prefix_length=3,
    )

    recalled = sum(
        1
        for source_index in range(1000)
        if any(
            candidate.source_index == source_index
            and candidate.target_index == ground_truth_positions[source_index]
            for candidate in candidates
        )
    )

    possible_pairs = 1000 * 1000
    reduction_percentage = 100 * (1 - len(candidates) / possible_pairs)

    assert recalled == 1000
    assert len(candidates) < possible_pairs
    assert reduction_percentage > 95.0
