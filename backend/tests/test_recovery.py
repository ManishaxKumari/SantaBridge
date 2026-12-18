from dataclasses import asdict
import random

import pytest

from app.matching import (
    MatchingError,
    recover_after_reveal,
    validate_assignment,
    withdraw_before_draw,
    withdraw_before_reveal,
)


def cycle_assignment():
    return {"A": "B", "B": "C", "C": "D", "D": "A"}


def test_withdrawal_before_draw_excludes_participant_from_both_sides():
    result = withdraw_before_draw(
        ["A", "B", "C", "D"],
        ["D"],
        draw_version=0,
        rng=random.Random(1),
    )

    assert "D" not in result.assignment
    assert "D" not in result.assignment.values()
    validate_assignment(["A", "B", "C"], result.assignment)
    assert result.metadata.scenario == "before_draw"
    assert result.metadata.previous_draw_version == 0
    assert result.metadata.new_draw_version == 1
    assert result.metadata.preserved_assignment_count == 0
    assert result.metadata.notification_recipient_ids == ()


def test_withdrawal_after_unrevealed_draw_supersedes_version():
    old_assignment = cycle_assignment()
    original = old_assignment.copy()
    result = withdraw_before_reveal(
        ["A", "B", "C", "D"],
        ["D"],
        old_assignment,
        draw_version=4,
        rng=random.Random(2),
    )

    assert "D" not in result.assignment
    assert "D" not in result.assignment.values()
    validate_assignment(["A", "B", "C"], result.assignment)
    assert result.metadata.previous_draw_version == 4
    assert result.metadata.new_draw_version == 5
    assert result.metadata.reveal_eligible_draw_version == 5
    assert result.metadata.superseded_draw_version == 4
    assert not result.metadata.previous_assignments_were_revealed
    assert old_assignment == original


def test_withdrawal_after_reveal_preserves_valid_old_assignments():
    old_assignment = cycle_assignment()
    result = recover_after_reveal(
        ["A", "B", "C", "D"],
        ["D"],
        old_assignment,
        draw_version=7,
        rng=random.Random(3),
    )

    assert result.assignment["A"] == "B"
    assert result.assignment["B"] == "C"
    assert "D" not in result.assignment
    assert "D" not in result.assignment.values()
    validate_assignment(["A", "B", "C"], result.assignment)
    assert result.metadata.scenario == "already_revealed"
    assert result.metadata.new_draw_version == 8
    assert result.metadata.preserved_assignment_count == 2
    assert result.metadata.changed_assignment_count == 1
    assert result.metadata.changed_assignment_participant_ids == ("C",)
    assert result.metadata.notification_recipient_ids == ("C",)
    assert set(result.metadata.affected_participant_ids) == {"A", "C", "D"}


def test_multiple_simultaneous_withdrawals_are_excluded_from_both_sides():
    result = recover_after_reveal(
        ["A", "B", "C", "D", "E"],
        ["D", "B"],
        {"A": "B", "B": "C", "C": "D", "D": "E", "E": "A"},
        draw_version=1,
        rng=random.Random(4),
    )

    assert not ({"B", "D"} & set(result.assignment))
    assert not ({"B", "D"} & set(result.assignment.values()))
    validate_assignment(["A", "C", "E"], result.assignment)
    assert result.metadata.withdrawn_participant_ids == ("D", "B")


def test_preserves_every_old_edge_that_can_be_kept_in_a_global_optimum():
    # With D gone, A -> B and B -> C can both remain. C must take A.
    old_assignment = cycle_assignment()
    result = recover_after_reveal(
        ["A", "B", "C", "D"],
        ["D"],
        old_assignment,
        draw_version=2,
        rng=random.Random(5),
    )

    assert result.assignment == {"A": "B", "B": "C", "C": "A"}
    assert result.metadata.preserved_assignment_count == 2


def test_recovery_metadata_identifies_ids_without_assignment_pairs():
    result = recover_after_reveal(
        ["A", "B", "C", "D"],
        ["D"],
        cycle_assignment(),
        draw_version=3,
        rng=random.Random(6),
    )
    metadata = asdict(result.metadata)

    assert "assignment" not in metadata
    assert "new_assignment" not in metadata
    assert all(isinstance(participant_id, str) for participant_id in metadata["notification_recipient_ids"])
    assert set(metadata["notification_recipient_ids"]).issubset(
        set(metadata["active_participant_ids"])
    )


def test_impossible_recovery_raises_without_returning_partial_assignment():
    previous = cycle_assignment()
    with pytest.raises(MatchingError, match="No valid draw"):
        recover_after_reveal(
            ["A", "B", "C", "D"],
            ["C", "D"],
            previous,
            forbidden_pairs=[("A", "B")],
            draw_version=5,
        )


def test_recovery_does_not_mutate_original_assignment():
    previous = cycle_assignment()
    original = previous.copy()
    result = recover_after_reveal(
        ["A", "B", "C", "D"],
        ["D"],
        previous,
        draw_version=5,
        rng=random.Random(7),
    )

    assert previous == original
    assert result.assignment is not previous


def test_unrevealed_redraw_does_not_preserve_old_assignment_as_an_objective():
    previous = cycle_assignment()
    original = previous.copy()
    result = withdraw_before_reveal(
        ["A", "B", "C", "D"],
        ["D"],
        previous,
        draw_version=9,
        preferred_givers={"A": ["B"]},
        rng=random.Random(8),
    )

    validate_assignment(["A", "B", "C"], result.assignment)
    assert previous == original
    assert result.assignment["B"] == "A"
    assert result.metadata.preserved_assignment_count == 0

