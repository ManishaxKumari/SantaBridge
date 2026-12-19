"""Randomized maximum bipartite matching for Secret Santa draws."""

import random
from collections.abc import Iterable, Mapping

from .constraints import MatchingError, validate_constraints
from .graph_builder import build_candidate_graph
from .preference_scorer import score_preferences
from .validator import validate_assignment


def generate_assignment(
    participants: Iterable[str],
    forbidden_pairs: Iterable[tuple[str, str]] = (),
    *,
    rng: random.Random | None = None,
    preferred_givers: Mapping[str, Iterable[str]] | None = None,
    edge_scores: Mapping[tuple[str, str], int] | None = None,
) -> dict[str, str]:
    """Generate a randomized valid draw, maximizing preferences when supplied.

    Without weights, a shuffled augmenting-path algorithm finds a perfect
    matching in O(VE). With soft preferences or explicit edge scores, the
    Hungarian algorithm finds a maximum-weight perfect matching in O(n^3).
    Weights never make a forbidden or self edge eligible. The Hungarian
    implementation is internal and has no external dependencies.
    """
    people, forbidden = validate_constraints(participants, forbidden_pairs)
    if len(people) < 2:
        raise MatchingError("A Secret Santa draw needs at least two participants.")

    randomizer = rng if rng is not None else random.SystemRandom()
    graph = build_candidate_graph(people, forbidden)
    if any(not recipients for recipients in graph.values()):
        raise MatchingError("No valid draw exists: at least one giver has no eligible recipient.")

    if preferred_givers is not None or edge_scores is not None:
        scores = score_preferences(people, preferred_givers)
        if edge_scores is not None:
            if not isinstance(edge_scores, Mapping):
                raise MatchingError("Edge scores must be a mapping of directed pairs to weights.")
            for edge, score in edge_scores.items():
                if (
                    not isinstance(edge, tuple)
                    or len(edge) != 2
                    or edge[0] not in set(people)
                    or edge[1] not in set(people)
                ):
                    raise MatchingError(f"Invalid weighted edge {edge!r}.")
                if isinstance(score, bool) or not isinstance(score, int) or score < 0:
                    raise MatchingError("Edge scores must be non-negative integers.")
                scores[edge] = scores.get(edge, 0) + score
        assignment = _maximum_weight_assignment(people, graph, scores, randomizer)
        validate_assignment(people, assignment, forbidden)
        return assignment

    # Process constrained givers first; randomize ties and each candidate order.
    giver_order = list(people)
    randomizer.shuffle(giver_order)
    giver_order.sort(key=lambda giver: len(graph[giver]))
    for recipients in graph.values():
        randomizer.shuffle(recipients)

    recipient_to_giver: dict[str, str] = {}

    def place(giver: str, visited: set[str]) -> bool:
        for recipient in graph[giver]:
            if recipient in visited:
                continue
            visited.add(recipient)
            incumbent = recipient_to_giver.get(recipient)
            if incumbent is None or place(incumbent, visited):
                recipient_to_giver[recipient] = giver
                return True
        return False

    for giver in giver_order:
        if not place(giver, set()):
            raise MatchingError("No valid draw exists for these hard restrictions.")

    assignment = {giver: recipient for recipient, giver in recipient_to_giver.items()}
    validate_assignment(people, assignment, forbidden)
    return assignment


def _maximum_weight_assignment(
    people: list[str],
    graph: dict[str, list[str]],
    scores: dict[tuple[str, str], int],
    randomizer: random.Random,
) -> dict[str, str]:
    """Solve the square assignment problem with the O(n^3) Hungarian algorithm.

    Forbidden edges receive a penalty larger than any possible total eligible
    edge score. If no all-eligible perfect matching exists, the selected result
    must use a forbidden edge and is rejected below.
    """
    n = len(people)
    giver_order = list(people)
    recipient_order = list(people)
    randomizer.shuffle(giver_order)
    randomizer.shuffle(recipient_order)

    allowed_edges = {(giver, recipient) for giver, recipients in graph.items() for recipient in recipients}
    forbidden_cost = max(scores.values(), default=0) * n + 1
    costs = [
        [
            -scores.get((giver, recipient), 0)
            if (giver, recipient) in allowed_edges
            else forbidden_cost
            for recipient in recipient_order
        ]
        for giver in giver_order
    ]

    # Hungarian algorithm for a square minimum-cost matrix, using 1-based
    # potentials and column-to-row links (p). It supports negative edge costs.
    u = [0] * (n + 1)
    v = [0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    for row in range(1, n + 1):
        p[0] = row
        column0 = 0
        min_cost = [float("inf")] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[column0] = True
            row0 = p[column0]
            delta = float("inf")
            column1 = 0
            for column in range(1, n + 1):
                if used[column]:
                    continue
                reduced = costs[row0 - 1][column - 1] - u[row0] - v[column]
                if reduced < min_cost[column]:
                    min_cost[column] = reduced
                    way[column] = column0
                if min_cost[column] < delta:
                    delta = min_cost[column]
                    column1 = column
            for column in range(n + 1):
                if used[column]:
                    u[p[column]] += delta
                    v[column] -= delta
                else:
                    min_cost[column] -= delta
            column0 = column1
            if p[column0] == 0:
                break
        while True:
            column1 = way[column0]
            p[column0] = p[column1]
            column0 = column1
            if column0 == 0:
                break

    assignment: dict[str, str] = {}
    for column in range(1, n + 1):
        giver = giver_order[p[column] - 1]
        recipient = recipient_order[column - 1]
        if (giver, recipient) not in allowed_edges:
            raise MatchingError("No valid draw exists for these hard restrictions.")
        assignment[giver] = recipient
    return assignment
