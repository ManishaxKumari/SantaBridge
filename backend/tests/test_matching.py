import random

import pytest

from app.matching import (
    MatchingError,
    build_candidate_graph,
    generate_assignment,
    score_preferences,
    validate_assignment,
)


def test_graph_removes_self_edges_and_directed_forbidden_edges():
    graph = build_candidate_graph(["A", "B", "C"], [("A", "B")])
    assert graph == {"A": ["C"], "B": ["A", "C"], "C": ["A", "B"]}


def test_generates_valid_cycle_and_is_repeatable_with_seed():
    people = ["A", "B", "C", "D"]
    first = generate_assignment(people, rng=random.Random(17))
    second = generate_assignment(people, rng=random.Random(17))
    assert first == second
    validate_assignment(people, first)


def test_weighted_preservation_edges_take_priority_then_soft_preferences_break_ties():
    assignment = generate_assignment(
        ["A", "B", "C", "D"],
        preferred_givers={"A": ["D"]},
        edge_scores={("A", "B"): 5, ("C", "D"): 5},
        rng=random.Random(17),
    )

    assert assignment["A"] == "B"
    assert assignment["C"] == "D"
    assert assignment["D"] == "A"


def test_finds_matching_that_requires_reassigning_an_earlier_choice():
    # A can only give to B; B can give to A or C; C can give to A or B.
    # The augmenting path must move the first choice to complete the draw.
    graph = {"A": ["B"], "B": ["A", "C"], "C": ["A", "B"]}
    # Encode the graph through forbidden pairs for the public API.
    people = list(graph)
    allowed = {(giver, recipient) for giver, recipients in graph.items() for recipient in recipients}
    forbidden = [
        (giver, recipient)
        for giver in people
        for recipient in people
        if giver != recipient and (giver, recipient) not in allowed
    ]
    result = generate_assignment(people, forbidden, rng=random.Random(3))
    validate_assignment(people, result, forbidden)


def test_reports_impossible_draw_when_giver_has_no_recipient():
    with pytest.raises(MatchingError, match="no eligible recipient"):
        generate_assignment(["A", "B"], [("A", "B")])


def test_reports_impossible_hall_condition_even_when_everyone_has_an_edge():
    people = ["A", "B", "C", "D"]
    # A and B can only give to C; each of C and D has at least one option.
    allowed = {("A", "C"), ("B", "C"), ("C", "A"), ("C", "B"), ("C", "D"), ("D", "A"), ("D", "B")}
    forbidden = [(g, r) for g in people for r in people if g != r and (g, r) not in allowed]
    with pytest.raises(MatchingError, match="No valid draw"):
        generate_assignment(people, forbidden)


@pytest.mark.parametrize(
    "people, forbidden, message",
    [
        (["A", "A"], [], "unique"),
        (["A", " "], [], "non-empty"),
        (["A", "B"], [("A", "unknown")], "unknown participant"),
        (["A"], [], "at least two"),
    ],
)
def test_rejects_invalid_inputs(people, forbidden, message):
    with pytest.raises(MatchingError, match=message):
        generate_assignment(people, forbidden)


def test_validator_rejects_duplicate_recipients_and_forbidden_assignment():
    with pytest.raises(MatchingError, match="receive exactly one"):
        validate_assignment(["A", "B", "C"], {"A": "B", "B": "C", "C": "B"})
    with pytest.raises(MatchingError, match="Forbidden assignment"):
        validate_assignment(["A", "B"], {"A": "B", "B": "A"}, [("A", "B")])


def test_empty_participant_list_is_rejected():
    with pytest.raises(MatchingError, match="at least two"):
        generate_assignment([])


def test_self_forbidden_pair_is_redundant_and_draw_remains_valid():
    people = ["A", "B", "C"]
    graph_without_pair = build_candidate_graph(people)
    graph_with_pair = build_candidate_graph(people, [("A", "A")])
    assert graph_with_pair == graph_without_pair

    assignment = generate_assignment(people, [("A", "A")], rng=random.Random(4))
    validate_assignment(people, assignment, [("A", "A")])


def test_validator_rejects_assignment_with_missing_giver():
    with pytest.raises(MatchingError, match="Every participant must have exactly one assignment"):
        validate_assignment(["A", "B", "C"], {"A": "B", "B": "C"})


def test_validator_rejects_self_assignment():
    with pytest.raises(MatchingError, match="Self-assignment"):
        validate_assignment(["A", "B"], {"A": "A", "B": "B"})


def test_many_randomized_draws_always_obey_hard_restrictions():
    people = ["A", "B", "C", "D", "E"]
    forbidden = [("A", "B"), ("C", "D"), ("E", "A"), ("B", "E")]

    for seed in range(100):
        assignment = generate_assignment(people, forbidden, rng=random.Random(seed))
        validate_assignment(people, assignment, forbidden)


def test_preferences_are_scored_in_giver_to_receiver_direction():
    scores = score_preferences(["A", "B", "C"], {"A": ["C"]})
    assert scores[("C", "A")] == 1
    assert scores.get(("A", "C"), 0) == 0


def test_matching_maximizes_preference_score_when_valid_assignment_exists():
    people = ["A", "B", "C"]
    # The only preferred edge is C -> A, and a valid three-person cycle can use it.
    assignment = generate_assignment(
        people,
        preferred_givers={"A": ["C"]},
        rng=random.Random(10),
    )
    assert assignment["C"] == "A"
    validate_assignment(people, assignment)


def test_preferred_pair_is_never_used_when_hard_forbidden():
    people = ["A", "B", "C"]
    forbidden = [("C", "A")]
    assignment = generate_assignment(
        people,
        forbidden,
        preferred_givers={"A": ["C"]},
        rng=random.Random(11),
    )
    assert assignment["C"] != "A"
    validate_assignment(people, assignment, forbidden)


def test_impossible_hard_graph_still_fails_with_preferences():
    people = ["A", "B"]
    forbidden = [("A", "B")]
    with pytest.raises(MatchingError, match="No valid draw"):
        generate_assignment(
            people,
            forbidden,
            preferred_givers={"B": ["A"]},
        )


def test_participants_without_preferences_remain_eligible():
    people = ["A", "B", "C", "D"]
    assignment = generate_assignment(
        people,
        preferred_givers={"A": ["B"]},
        rng=random.Random(12),
    )
    assert set(assignment) == set(people)
    assert set(assignment.values()) == set(people)
    validate_assignment(people, assignment)


def test_equal_score_solutions_are_valid():
    people = ["A", "B", "C", "D"]
    assignments = set()
    for seed in range(10):
        assignment = generate_assignment(
            people,
            preferred_givers={},
            rng=random.Random(seed),
        )
        validate_assignment(people, assignment)
        assignments.add(tuple(sorted(assignment.items())))
    assert len(assignments) > 1


def test_preference_matching_is_reproducible_with_seed():
    people = ["A", "B", "C", "D"]
    preferences = {"A": ["C"], "D": ["B"]}
    first = generate_assignment(people, preferred_givers=preferences, rng=random.Random(25))
    second = generate_assignment(people, preferred_givers=preferences, rng=random.Random(25))
    assert first == second

