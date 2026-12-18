"""Translate receiver preferences into sparse giver-to-recipient scores."""

from collections.abc import Iterable, Mapping

from .constraints import MatchingError


def score_preferences(
    participants: Iterable[str],
    preferred_givers: Mapping[str, Iterable[str]] | None = None,
) -> dict[tuple[str, str], int]:
    """Return positive scores keyed by (giver, receiver); all other scores are zero.

    The input is receiver -> preferred givers. For example, if A prefers gifts
    from C, the returned score is for the edge (C, A). Each preferred edge is
    worth one point, so the matching maximizes the number of preferences met.
    Self edges are omitted because they can never be valid Secret Santa edges.
    """
    people = list(participants)
    known = set(people)
    if preferred_givers is None:
        return {}
    if not isinstance(preferred_givers, Mapping):
        raise MatchingError("Preferred givers must be a receiver-to-givers mapping.")

    scores: dict[tuple[str, str], int] = {}
    for receiver, givers in preferred_givers.items():
        if receiver not in known:
            raise MatchingError(f"Preference receiver {receiver!r} is not a participant.")
        if isinstance(givers, (str, bytes)) or not isinstance(givers, Iterable):
            raise MatchingError(f"Preferred givers for {receiver!r} must be a list of participant IDs.")
        for giver in givers:
            if giver not in known:
                raise MatchingError(f"Preferred giver {giver!r} is not a participant.")
            if giver != receiver:
                scores[(giver, receiver)] = 1
    return scores
