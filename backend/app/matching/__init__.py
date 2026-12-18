"""Constraint-aware Secret Santa matching engine."""

from .constraints import MatchingError, validate_constraints
from .graph_builder import build_candidate_graph
from .matcher import generate_assignment
from .preference_scorer import score_preferences
from .recovery import (
    RecoveryMetadata,
    WithdrawalResult,
    recover_after_reveal,
    withdraw_before_draw,
    withdraw_before_reveal,
)
from .validator import validate_assignment

__all__ = [
    "MatchingError",
    "RecoveryMetadata",
    "WithdrawalResult",
    "build_candidate_graph",
    "generate_assignment",
    "score_preferences",
    "recover_after_reveal",
    "validate_assignment",
    "validate_constraints",
    "withdraw_before_draw",
    "withdraw_before_reveal",
]
