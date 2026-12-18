"""Input validation for hard giver-to-recipient restrictions."""

from collections.abc import Iterable


class MatchingError(ValueError):
    """Raised when inputs are invalid or no valid perfect draw exists."""


def validate_constraints(
    participants: Iterable[str], forbidden_pairs: Iterable[tuple[str, str]] = ()
) -> tuple[list[str], set[tuple[str, str]]]:
    """Validate participant IDs and directed (giver, recipient) restrictions."""
    people = list(participants)
    if any(not isinstance(person, str) or not person.strip() for person in people):
        raise MatchingError("Participant IDs must be non-empty strings.")
    if len(set(people)) != len(people):
        raise MatchingError("Participant IDs must be unique.")

    known = set(people)
    forbidden: set[tuple[str, str]] = set()
    for pair in forbidden_pairs:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise MatchingError("Each forbidden pair must contain a giver and recipient ID.")
        giver, recipient = pair
        if giver not in known or recipient not in known:
            raise MatchingError(f"Forbidden pair {pair!r} contains an unknown participant.")
        forbidden.add((giver, recipient))
    return people, forbidden
