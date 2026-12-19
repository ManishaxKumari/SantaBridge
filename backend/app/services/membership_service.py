"""Membership queries and invitation-code business rules."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import secrets
from uuid import uuid4

from app.repositories.event_repository import EventRepository
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.participant_repository import ParticipantRepository
from app.repositories.rate_limit_repository import (
    InMemoryRateLimitRepository,
    RateLimitExceededError,
    RateLimitRepository,
)
from app.schemas.events import EventInvitePreview
from app.schemas.invitations import InvitationSummary, MyEventMembership
from app.schemas.participants import ParticipantJoinRequest, ParticipantResponse
from app.services.event_service import EventNotFoundError
from app.services.participant_service import (
    JoinDeadlinePassedError,
    ParticipantConflictError,
    ParticipantService,
)


class InvitationNotFoundError(LookupError):
    """Invitation code is unknown, expired, revoked, or unusable."""


class InvitationAuthorizationError(PermissionError):
    """Only the organizer may manage an event's invitation codes."""


class MembershipService:
    def __init__(self, events: EventRepository, participants: ParticipantRepository) -> None:
        self._events = events
        self._participants = participants

    def list_my_events(self, user_id: str) -> list[MyEventMembership]:
        by_event: dict[str, dict[str, object]] = {}
        for membership in self._participants.list_by_user(user_id):
            event_id = str(membership["event_id"])
            by_event[event_id] = {"membership": membership, "organizer": False}
        for event in self._events.list_by_organizer(user_id):
            by_event.setdefault(event.event_id, {"membership": None, "organizer": True})
            if by_event[event.event_id]["membership"] is not None:
                by_event[event.event_id]["organizer"] = True

        result: list[MyEventMembership] = []
        for event_id, ownership in by_event.items():
            event = self._events.get(event_id)
            if event is None:
                # Ignore dangling indexes instead of exposing partial records.
                continue
            membership = ownership["membership"]
            is_organizer = bool(ownership["organizer"])
            role = (
                "organizer_and_member" if is_organizer and membership is not None
                else "organizer" if is_organizer
                else "member"
            )
            result.append(MyEventMembership(
                event_id=event.event_id,
                name=event.name,
                budget=event.budget,
                status=event.status,
                draw_version=event.draw_version,
                join_deadline=event.join_deadline,
                wishlist_deadline=event.wishlist_deadline,
                active_participant_count=event.active_participant_count or 0,
                role=role,
                participant_id=(str(membership["participant_id"]) if membership else None),
                participant_status=(str(membership["status"]) if membership else None),
                display_name=(str(membership["display_name"]) if membership else None),
                joined_at=(membership["joined_at"] if membership else None),
            ))
        return sorted(result, key=lambda item: item.join_deadline, reverse=True)


class InvitationService:
    def __init__(
        self,
        events: EventRepository,
        participants: ParticipantRepository,
        invitations: InvitationRepository,
        rate_limits: RateLimitRepository | None = None,
    ) -> None:
        self._events = events
        self._participants = participants
        self._invitations = invitations
        self._rate_limits = rate_limits or InMemoryRateLimitRepository()
        self._participant_service = ParticipantService(events, participants)

    def _rate_limit(
        self, action: str, user_id: str, *, limit: int, window_seconds: int
    ) -> None:
        self._rate_limits.consume(
            f"invitation:{action}:{user_id}",
            limit=limit,
            window_seconds=window_seconds,
        )

    @staticmethod
    def digest(code: str) -> str:
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    def create(self, event_id: str, user_id: str, expires_in_hours: int) -> dict[str, object]:
        event = self._events.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        if event.organizer_id != user_id:
            raise InvitationAuthorizationError
        self._rate_limit("create", user_id, limit=5, window_seconds=3600)
        if event.status != "open":
            raise ParticipantConflictError("Invitations can only be created for open events.")

        now = datetime.now(timezone.utc)
        if now >= event.join_deadline:
            raise ParticipantConflictError("The event join deadline has passed.")
        expires_at = min(
            now + timedelta(hours=expires_in_hours), event.join_deadline
        )
        code = secrets.token_urlsafe(32)
        record: dict[str, object] = {
            "invitation_id": f"inv_{uuid4().hex}",
            "event_id": event_id,
            "code_digest": self.digest(code),
            "created_by": user_id,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "expires_at_epoch": Decimal(str(expires_at.timestamp())),
            "revoked": False,
        }
        self._invitations.create(record)
        return {
            "invitation_id": record["invitation_id"],
            "event_id": event_id,
            "code": code,
            "expires_at": expires_at,
        }

    def list_for_event(self, event_id: str, user_id: str) -> list[InvitationSummary]:
        event = self._events.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        if event.organizer_id != user_id:
            raise InvitationAuthorizationError

        now = datetime.now(timezone.utc)
        summaries: list[InvitationSummary] = []
        for record in self._invitations.list_for_event(event_id):
            expires_at = record["expires_at"]
            if isinstance(expires_at, str):
                expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if record.get("revoked"):
                state = "revoked"
            elif expires_at <= now:
                state = "expired"
            elif event.status != "open":
                state = "unavailable"
            else:
                state = "active"
            summaries.append(InvitationSummary(
                invitation_id=str(record["invitation_id"]),
                event_id=event_id,
                created_at=record["created_at"],
                expires_at=expires_at,
                status=state,
            ))
        return summaries

    def resolve(self, code: str, user_id: str = "local-service") -> EventInvitePreview:
        self._rate_limit("resolve", user_id, limit=30, window_seconds=60)
        record = self._usable_record(code)
        event = self._events.get(str(record["event_id"]))
        if event is None or event.status != "open" or datetime.now(timezone.utc) > event.join_deadline:
            raise InvitationNotFoundError
        return EventInvitePreview(
            event_id=event.event_id,
            name=event.name,
            budget=event.budget,
            join_deadline=event.join_deadline,
            status=event.status,
            active_participant_count=event.active_participant_count,
        )

    def join(
        self,
        code: str,
        user_id: str,
        display_name: str,
        *,
        expected_event_id: str | None = None,
    ) -> ParticipantResponse:
        self._rate_limit("join", user_id, limit=10, window_seconds=60)
        record = self._usable_record(code)
        event_id = str(record["event_id"])
        if expected_event_id is not None and event_id != expected_event_id:
            raise InvitationNotFoundError
        event = self._events.get(event_id)
        if event is None:
            raise InvitationNotFoundError
        if event.status != "open":
            raise ParticipantConflictError("Event is not open for joining.")
        if datetime.now(timezone.utc) > event.join_deadline:
            raise JoinDeadlinePassedError("Event join deadline has passed.")
        request = ParticipantJoinRequest(user_id=user_id, display_name=display_name)
        try:
            return self._participant_service.join_event(
                event_id, request, invitation_digest=str(record["code_digest"])
            )
        except ParticipantConflictError as exc:
            # DynamoDB transaction performs a final expiration/revocation check;
            # do not reveal invitation state details to a joining client.
            if "persistence was rejected" in str(exc) or "state changed" in str(exc):
                raise InvitationNotFoundError from exc
            raise

    def revoke(self, event_id: str, invitation_id: str, user_id: str) -> bool:
        event = self._events.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        if event.organizer_id != user_id:
            raise InvitationAuthorizationError
        self._rate_limit("revoke", user_id, limit=10, window_seconds=3600)
        return self._invitations.revoke(event_id, invitation_id)

    def _usable_record(self, code: str) -> dict[str, object]:
        record = self._invitations.get_by_digest(self.digest(code))
        if record is None or record.get("revoked"):
            raise InvitationNotFoundError
        if float(record["expires_at_epoch"]) <= datetime.now(timezone.utc).timestamp():
            raise InvitationNotFoundError
        return record
