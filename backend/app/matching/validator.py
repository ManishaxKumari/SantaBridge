"""Independent checks for generated giver-to-recipient assignments."""

from collections.abc import Mapping, Iterable

from .constraints import MatchingError, validate_constraints


def validate_assignment(
    participants: Iterable[str],
    assignment: Mapping[str, str],
    forbidden_pairs: Iterable[tuple[str, str]] = (),
) -> None:
    """Raise MatchingError unless assignment is a valid one-to-one Secret Santa draw."""
    people, forbidden = validate_constraints(participants, forbidden_pairs)
    expected = set(people)
    if set(assignment) != expected:
        raise MatchingError("Every participant must have exactly one assignment.")
    recipients = list(assignment.values())
    if set(recipients) != expected or len(recipients) != len(expected):
        raise MatchingError("Every participant must receive exactly one gift.")
    for giver, recipient in assignment.items():
        if giver == recipient:
            raise MatchingError(f"Self-assignment is not allowed: {giver!r}.")
        if (giver, recipient) in forbidden:
            raise MatchingError(f"Forbidden assignment: {giver!r} -> {recipient!r}.")
