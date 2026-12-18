"""Build the directed candidate graph after removing impossible assignments."""

from collections.abc import Iterable

from .constraints import validate_constraints


def build_candidate_graph(
    participants: Iterable[str], forbidden_pairs: Iterable[tuple[str, str]] = ()
) -> dict[str, list[str]]:
    """Return each giver's allowed recipients, excluding self and forbidden pairs."""
    people, forbidden = validate_constraints(participants, forbidden_pairs)
    return {
        giver: [
            recipient
            for recipient in people
            if recipient != giver and (giver, recipient) not in forbidden
        ]
        for giver in people
    }
