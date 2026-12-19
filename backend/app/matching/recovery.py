"""Pure dropout workflows for Secret Santa draws.

Algorithm and complexity:
    Withdrawn IDs are removed from both sides of the graph before matching.
    Before-draw and unrevealed-draw scenarios call the normal matcher. After
    reveal, each still-active old edge that remains hard-constraint-eligible
    receives a weight of n+1. User soft-preference edges receive one additional
    point, so the existing Hungarian solver first maximizes preserved giver
    assignments and then uses preferences as a tie-breaker. Revealed recovery
    costs O(n^3) time and O(n^2) space for n active participants. The normal
    matcher costs O(VE) without preferences or O(n^3) with preferences.

Assumptions:
    Draw versions are non-negative integers, starting at zero before the first
    draw. A previous draw is a complete one-to-one assignment with no self
    assignments. "Changed" counts active givers whose recipient changed;
    "affected" includes withdrawn IDs and endpoints of changed old/new edges.
    Private notification candidates are only active givers whose assignment
    changed.

Limitations:
    This module does not persist versions, control assignment retrieval, retain
    an audit log, or send notifications. The caller must expose only the latest
    version for reveal/retrieval, keep previous revealed history, and route
    notifications privately. Already revealed information cannot be revoked.
    No notification content or recipient name is produced here.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from .constraints import MatchingError, validate_constraints
from .graph_builder import build_candidate_graph
from .matcher import generate_assignment
from .preference_scorer import score_preferences
from .validator import validate_assignment

Scenario = Literal["before_draw", "drawn_unrevealed", "already_revealed"]


@dataclass(frozen=True)
class RecoveryMetadata:
    """Safe-to-route recovery details; this object contains no assignment map."""

    scenario: Scenario
    withdrawn_participant_ids: tuple[str, ...]
    active_participant_ids: tuple[str, ...]
    previous_draw_version: int
    new_draw_version: int
    reveal_eligible_draw_version: int
    preserved_assignment_count: int
    changed_assignment_count: int
    changed_assignment_participant_ids: tuple[str, ...]
    affected_participant_ids: tuple[str, ...]
    notification_recipient_ids: tuple[str, ...]
    superseded_draw_version: int | None
    previous_assignments_were_revealed: bool


@dataclass(frozen=True)
class WithdrawalResult:
    """New private draw plus metadata for trusted orchestration code."""

    assignment: dict[str, str]
    metadata: RecoveryMetadata
    

def withdraw_before_draw(
    participants: Iterable[str],
    withdrawn_participant_ids: Iterable[str],
    forbidden_pairs: Iterable[tuple[str, str]] = (),
    *,
    preferred_givers: Mapping[str, Iterable[str]] | None = None,
    draw_version: int = 0,
    rng=None,
) -> WithdrawalResult:
    """Exclude withdrawals and make the event's first draw; no old draw is kept."""
    return _run_withdrawal(
        participants,
        withdrawn_participant_ids,
        forbidden_pairs,
        scenario="before_draw",
        previous_assignment=None,
        preferred_givers=preferred_givers,
        draw_version=draw_version,
        rng=rng,
    )


def withdraw_before_reveal(
    participants: Iterable[str],
    withdrawn_participant_ids: Iterable[str],
    previous_assignment: Mapping[str, str],
    forbidden_pairs: Iterable[tuple[str, str]] = (),
    *,
    preferred_givers: Mapping[str, Iterable[str]] | None = None,
    draw_version: int,
    rng=None,
) -> WithdrawalResult:
    """Supersede an unrevealed draw with a fresh draw for the active members."""
    return _run_withdrawal(
        participants,
        withdrawn_participant_ids,
        forbidden_pairs,
        scenario="drawn_unrevealed",
        previous_assignment=previous_assignment,
        preferred_givers=preferred_givers,
        draw_version=draw_version,
        rng=rng,
    )


def recover_after_reveal(
    participants: Iterable[str],
    withdrawn_participant_ids: Iterable[str],
    previous_assignment: Mapping[str, str],
    forbidden_pairs: Iterable[tuple[str, str]] = (),
    *,
    draw_version: int,
    preferred_givers: Mapping[str, Iterable[str]] | None = None,
    rng=None,
) -> WithdrawalResult:
    """Re-match after reveal while preserving the maximum number of valid old edges.

    Every still-active previous edge that remains allowed receives a score
    larger than the maximum possible sum of soft preference points. The
    existing Hungarian solver therefore first minimizes changed giver
    assignments globally, then maximizes soft preferences without compromising
    that objective. It never selects forbidden or self edges. Complexity is
    O(n^3) time and O(n^2) space for the active participant count.
    """
    return _run_withdrawal(
        participants,
        withdrawn_participant_ids,
        forbidden_pairs,
        scenario="already_revealed",
        previous_assignment=previous_assignment,
        preferred_givers=None,
        draw_version=draw_version,
        rng=rng,
        recovery_preferences=preferred_givers,
    )


def _run_withdrawal(
    participants: Iterable[str],
    withdrawn_participant_ids: Iterable[str],
    forbidden_pairs: Iterable[tuple[str, str]],
    *,
    scenario: Scenario,
    previous_assignment: Mapping[str, str] | None,
    preferred_givers: Mapping[str, Iterable[str]] | None,
    draw_version: int,
    rng,
    recovery_preferences: Mapping[str, Iterable[str]] | None = None,
) -> WithdrawalResult:
    people, forbidden = validate_constraints(participants, forbidden_pairs)
    if isinstance(draw_version, bool) or not isinstance(draw_version, int) or draw_version < 0:
        raise MatchingError("Draw version must be a non-negative integer.")

    withdrawn = list(dict.fromkeys(withdrawn_participant_ids))
    known = set(people)
    if not withdrawn:
        raise MatchingError("At least one participant must withdraw.")
    unknown = [participant_id for participant_id in withdrawn if participant_id not in known]
    if unknown:
        raise MatchingError(f"Withdrawn participant {unknown[0]!r} is not in the event.")
    # Validate preference references against the whole event before filtering
    # out preferences that mention someone who withdrew.
    if preferred_givers is not None:
        score_preferences(people, preferred_givers)
    if recovery_preferences is not None:
        score_preferences(people, recovery_preferences)

    if scenario == "before_draw" and previous_assignment is not None:
        raise MatchingError("A before-draw withdrawal cannot have a previous assignment.")
    if scenario != "before_draw":
        if previous_assignment is None:
            raise MatchingError("A previous assignment is required for this withdrawal scenario.")
        # Check old draw shape and one-to-one structure. Current hard restrictions
        # may differ, so do not require every old edge to remain currently allowed.
        validate_assignment(people, previous_assignment)
        previous_assignment = dict(previous_assignment)

    active = [person for person in people if person not in set(withdrawn)]
    active_set = set(active)
    active_forbidden = [
        (giver, recipient)
        for giver, recipient in forbidden
        if giver in active_set and recipient in active_set
    ]
    active_preferences = _filter_preferences(
        recovery_preferences if scenario == "already_revealed" else preferred_givers,
        active_set,
    )

    if scenario == "already_revealed":
        assert previous_assignment is not None
        allowed_edges = {
            (giver, recipient)
            for giver, recipients in build_candidate_graph(active, active_forbidden).items()
            for recipient in recipients
        }
        preservation_scores: dict[tuple[str, str], int] = {}
        for giver, recipient in previous_assignment.items():
            edge = (giver, recipient)
            if giver in active_set and recipient in active_set and edge in allowed_edges:
                # One preserved assignment outweighs every possible soft
                # preference point (at most one per active receiver).
                preservation_scores[edge] = len(active) + 1
        # The existing maximum-weight solver prioritizes preservation weights;
        # real user preferences are the lower-priority score.
        assignment = generate_assignment(
            active,
            active_forbidden,
            rng=rng,
            preferred_givers=active_preferences,
            edge_scores=preservation_scores,
        )
    else:
        assignment = generate_assignment(
            active,
            active_forbidden,
            rng=rng,
            preferred_givers=active_preferences,
        )

    # Defensive independent validation before constructing any result. If the
    # matcher fails or validation raises, no partial result escapes this function.
    validate_assignment(active, assignment, active_forbidden)

    old = previous_assignment or {}
    preserved = sum(
        1 for giver, recipient in assignment.items() if old.get(giver) == recipient
    )
    changed_givers = tuple(
        giver for giver in active if giver in old and old[giver] != assignment[giver]
    )
    if scenario == "before_draw":
        changed_givers = ()
    changed_set = set(changed_givers)

    affected = set(withdrawn) | changed_set
    if previous_assignment is not None:
        # Include the giver and recipient endpoints of any edge that changed.
        for giver in active:
            old_recipient = previous_assignment[giver]
            new_recipient = assignment[giver]
            if old_recipient != new_recipient:
                affected.update((giver, old_recipient, new_recipient))

    metadata = RecoveryMetadata(
        scenario=scenario,
        withdrawn_participant_ids=tuple(withdrawn),
        active_participant_ids=tuple(active),
        previous_draw_version=draw_version,
        new_draw_version=draw_version + 1,
        reveal_eligible_draw_version=draw_version + 1,
        preserved_assignment_count=preserved,
        changed_assignment_count=len(changed_givers),
        changed_assignment_participant_ids=changed_givers,
        affected_participant_ids=tuple(person for person in people if person in affected),
        notification_recipient_ids=tuple(person for person in changed_givers if person not in set(withdrawn)),
        superseded_draw_version=draw_version if scenario == "drawn_unrevealed" else None,
        previous_assignments_were_revealed=scenario == "already_revealed",
    )
    return WithdrawalResult(assignment=dict(assignment), metadata=metadata)


def _filter_preferences(
    preferences: Mapping[str, Iterable[str]] | None,
    active_participants: set[str],
) -> dict[str, list[str]] | None:
    """Drop preferences involving withdrawn participants before scoring."""
    if preferences is None:
        return None
    filtered: dict[str, list[str]] = {}
    for receiver, givers in preferences.items():
        if receiver in active_participants:
            filtered[receiver] = [giver for giver in givers if giver in active_participants]
    return filtered
