# Secret Santa, Sorted — Backend API Design

This document defines the business HTTP contract. The current FastAPI app
implements health, event, participant, wishlist, preference, restriction,
draw-generation, reveal, own-assignment retrieval, and participant withdrawal/
recovery endpoints. Business data is stored temporarily in memory. Verified
authentication, durable persistence, and notification delivery are not
implemented.

## 1. Current backend and matching interfaces

The current backend contains the framework-independent `app/matching/`
package and FastAPI routes for health, events, participants, wishlists,
participant preferences/restrictions, draw generation/reveal, own-assignment
retrieval, and participant withdrawal/recovery. Business APIs use process-local
in-memory repositories. Verified authentication and durable persistence are
not implemented.

Public matching functions exported from `app.matching`:

- `generate_assignment(participants, forbidden_pairs=(), *, rng=None,
  preferred_givers=None) -> dict[giver_id, recipient_id]`
- `withdraw_before_draw(participants, withdrawn_participant_ids,
  forbidden_pairs=(), *, preferred_givers=None, draw_version=0, rng=None)`
- `withdraw_before_reveal(participants, withdrawn_participant_ids,
  previous_assignment, forbidden_pairs=(), *, preferred_givers=None,
  draw_version, rng=None)`
- `recover_after_reveal(participants, withdrawn_participant_ids,
  previous_assignment, forbidden_pairs=(), *, draw_version,
  preferred_givers=None, rng=None)`
- `validate_assignment(participants, assignment, forbidden_pairs=())`

`forbidden_pairs` is a collection of directed `(giver_id, recipient_id)` pairs.
`preferred_givers` is a mapping from receiver ID to preferred giver IDs. The
recovery functions return a `WithdrawalResult` with a full assignment and
separate metadata. That full result is for trusted service code only; it must
not be serialized directly into a participant-facing response.

## 2. API conventions

- Base path: `/api/v1`.
- JSON request/response bodies use `snake_case`.
- IDs are opaque strings. Display names are separate fields and must not be
  substituted for IDs in authorization checks.
- Timestamps are ISO 8601 UTC strings.
- Authentication is a bearer JWT issued by Amazon Cognito when auth is added.
  The authenticated subject maps to exactly one internal `user_id`.
- Event state is one of `open`, `drawn`, `revealed`, or `closed`. `drawn` means
  a current assignment set exists but has not been revealed. A revealed draw
  remains historically revealed after recovery; recovery creates a newer draw
  version and does not erase knowledge of earlier assignments.
- Every write that depends on a draw version accepts `expected_draw_version`
  or a path version. The service performs a conditional state/version update
  so concurrent requests cannot silently overwrite a newer draw.
- Errors use `application/problem+json` with `{ "code", "message", "request_id" }`.
  Error messages must not contain assignment pairs or private wishlist data.
- Current draw, reveal, and assignment handlers use FastAPI's JSON
  `{"detail":{"code":"...","message":"..."}}` envelope. Other earlier
  routes may still use string-valued `detail`; standardizing all errors remains
  future work.

## 3. Endpoint contract

### 3.1 Create an event

**POST** `/api/v1/events`

Purpose: create an event. The caller becomes its organizer.

Request:

```json
{
  "name": "Winter gift exchange",
  "budget": { "amount": 30.00, "currency": "USD" },
  "join_deadline": "2026-12-10T23:59:00Z",
  "wishlist_deadline": "2026-12-15T23:59:00Z"
}
```

Response `201`:

```json
{
  "event_id": "evt_opaque",
  "name": "Winter gift exchange",
  "organizer_id": "usr_opaque",
  "budget": { "amount": 30.00, "currency": "USD" },
  "join_deadline": "2026-12-10T23:59:00Z",
  "wishlist_deadline": "2026-12-15T23:59:00Z",
  "status": "open",
  "draw_version": 0,
  "created_at": "2026-11-20T10:00:00Z"
}
```

Statuses: `201`, `400` invalid fields, `401` unauthenticated, `422` invalid
deadline/budget combination, `429` rate limited.

Authentication: required. Authorization: any authenticated user may create an
event; `organizer_id` is derived from the token, never accepted from the body.

### 3.2 Fetch event details

**GET** `/api/v1/events/{event_id}`

Purpose: retrieve event configuration and state without private assignments,
preferences, or wishlists.

Request JSON: none.

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "name": "Winter gift exchange",
  "organizer_id": "usr_opaque",
  "budget": { "amount": 30.00, "currency": "USD" },
  "join_deadline": "2026-12-10T23:59:00Z",
  "wishlist_deadline": "2026-12-15T23:59:00Z",
  "status": "open",
  "active_participant_count": 8,
  "draw_version": 0
}
```

Statuses: `200`, `401`, `403` caller is not a member/organizer, `404` unknown
event.

Authentication: required. Authorization: organizer and active event members.
Invitation-link preview, if needed, should be a separate limited endpoint.

### 3.3 Join an event

**POST** `/api/v1/events/{event_id}/join`

Purpose: join an open event before its join deadline. The current local-only
implementation accepts `user_id` and `display_name` in the request because
authentication is not implemented. This is a development exception: production
must derive user identity from verified authentication context and validate an
invitation token when invitation support is implemented.

Request:

```json
{ "user_id": "dev-user-123", "display_name": "Sam" }
```

Response `201`:

```json
{
  "participant_id": "par_opaque",
  "event_id": "evt_opaque",
  "display_name": "Sam",
  "status": "active",
  "joined_at": "2026-11-21T09:00:00Z"
}
```

Statuses: `201`, `401` once authentication is added, `404` event not found,
`409` already joined or event not open, `410` join deadline passed, `422`
invalid request.

Authentication: temporarily absent. Development identity is client supplied and
must never be trusted in production. A user may have only one participant
record per event. Invitation validation is not implemented yet.

### 3.4 List participants

**GET** `/api/v1/events/{event_id}/participants`

Purpose: list roster data only. Never return restrictions, preferences,
wishlists, giver/recipient pairs, or assignment status by participant.

Request JSON: none. Optional query: `?cursor=...&limit=50`.

Response `200`:

```json
{
  "items": [
    {
      "participant_id": "par_opaque",
      "display_name": "Sam",
      "status": "active",
      "joined_at": "2026-11-21T09:00:00Z"
    }
  ],
  "next_cursor": null
}
```

Statuses: `200`, `401`, `403`, `404`, `422` invalid pagination.

Authentication: required. Authorization: organizer and active event members.
The current development route has no authorization until authentication is
integrated; it returns roster fields only and omits `user_id` and private data.

### 3.5 Submit and retrieve hard restrictions

**PUT** `/api/v1/events/{event_id}/participants/me/restrictions`

Purpose: replace the caller's restrictions. `forbidden_giver_ids` means people
from whom this participant does not want to receive; each becomes
`giver_id -> current_participant_id`. `forbidden_recipient_ids` means people
the caller does not want to gift; each becomes
`current_participant_id -> recipient_id`.

PUT request (development identity is temporary):

```json
{
  "user_id": "dev-user-123",
  "forbidden_giver_ids": ["par_giver_1"],
  "forbidden_recipient_ids": ["par_recipient_1"]
}
```

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "participant_id": "par_opaque",
  "forbidden_giver_ids": ["par_giver_1"],
  "forbidden_recipient_ids": ["par_recipient_1"],
  "updated_at": "2026-12-01T12:00:00Z"
}
```

The PUT replaces both lists. Empty lists clear a restriction type. Duplicate,
empty, self, cross-event, and inactive references are rejected.

`GET /api/v1/events/{event_id}/participants/me/restrictions?user_id={development_user_id}`
returns the caller's own lists; if none were submitted, both lists are empty.

Statuses: `200`, `403` caller is not active in the event, `404` event not
found, `409` event is not open, `422` invalid or non-active referenced
participant.

Authentication: temporarily absent. `user_id` is client supplied for local
development only; production must derive it from verified auth. The service
maps `forbidden_giver_ids` to `(giver_id, current_participant_id)` and
`forbidden_recipient_ids` to `(current_participant_id, recipient_id)`. Responses
contain only the caller's settings.

### 3.6 Submit and retrieve soft preferences

**PUT** `/api/v1/events/{event_id}/participants/me/preferences`

Purpose: replace preferred giver IDs. These are soft preferences only.

PUT request (development identity is temporary):

```json
{ "user_id": "dev-user-123", "preferred_giver_ids": ["par_giver_1", "par_giver_2"] }
```

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "participant_id": "par_opaque",
  "preferred_giver_ids": ["par_giver_1", "par_giver_2"],
  "updated_at": "2026-12-01T12:00:00Z"
}
```

`GET /api/v1/events/{event_id}/participants/me/preferences?user_id={development_user_id}`
returns the caller's own preferred giver list; if no preferences were
submitted, the list is empty. PUT replaces the list.

Statuses: `200`, `403` caller is not active in the event, `404` event not
found, `409` event is not open, `422` duplicate, self, cross-event, or inactive
giver ID.

Authentication: temporarily absent. `user_id` is client supplied for local
development only; production must derive identity from verified auth. A
preference becomes a soft giver-to-recipient score. It cannot enable a self or
forbidden edge because the matching engine builds candidates from hard
constraints independently. Responses contain only the caller's preferences.

### 3.7 Submit or update a wishlist

**POST** `/api/v1/events/{event_id}/wishlist`

Purpose: replace the caller's own wishlist. The current development contract
accepts `user_id` in the body because authentication is not implemented. In
production, derive identity from verified auth context and never trust a
client-supplied user ID.

Request:

```json
{
  "user_id": "dev-user-123",
  "items": [
    {
      "product_name": "Wireless headphones",
      "description": "Over-ear, any color",
      "estimated_price": 2499.00
    }
  ]
}
```

`items` may be empty. Each estimated price must be a positive decimal amount
with at most two decimal places. Item currency is inherited from the event and
is not independently accepted from the client.

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "participant_id": "par_opaque",
  "submitted": true,
  "items": [
    {
      "item_id": "wli_opaque",
      "product_name": "Wireless headphones",
      "description": "Over-ear, any color",
      "estimated_price": "2499.00",
      "currency": "INR",
      "amazon_search_url": "https://www.amazon.in/s?k=Wireless+headphones"
    }
  ],
  "updated_at": "2026-12-01T12:00:00Z",
  "discovery": {
    "title": "Find other items?",
    "search_query": "gift ideas",
    "amazon_search_url": "https://www.amazon.in/s?k=gift+ideas"
  }
}
```

The Amazon URLs are safely URL-encoded search links only. No Amazon API is
called and no price, image, rating, or availability data is fetched. The
estimated price is participant-provided and is not verified.

Statuses: `200`, `403` caller is not an active participant, `404` event not
found, `409` event is not open or the wishlist deadline has passed, `422`
invalid product name, price, or request shape.

Authentication: temporarily absent. Development identity is client supplied
and must never be trusted in production. The service checks that this identity
maps to an active participant in this event.

### 3.8 Retrieve my wishlist

**GET** `/api/v1/events/{event_id}/wishlist/me?user_id={development_user_id}`

Purpose: retrieve only the caller's own wishlist. `user_id` is a development
query parameter only; production derives it from authentication. If no wishlist
has been submitted, return `200` with `submitted: false`, `items: []`, and
`updated_at: null`. Search discovery information is still returned.

Authentication: temporarily absent. Authorization is enforced against the
event's participant repository in the current development implementation. The
response never accepts a participant ID and never returns another participant's
wishlist. A missing/inactive participant receives `403`; an unknown event gets
`404`.

### 3.9 Generate a draw

**POST** `/api/v1/events/{event_id}/draws`

Purpose: generate and persist a new private assignment version. This endpoint
is implemented with the in-memory repositories. The response contains draw
metadata only, never assignments. Only an organizer may call it; during local
development this is the configured `dev_organizer_id`, not a verified identity.

Request:

```json
{ "expected_draw_version": 0 }
```

Response `201`:

```json
{
  "event_id": "evt_opaque",
  "draw_version": 1,
  "status": "drawn",
  "participant_count": 8,
  "reveal_eligible": true,
  "generated_at": "2026-12-12T18:00:00Z"
}
```

Statuses: `201`, `403` not organizer, `404` event not found, `409` stale
version, wrong event state, or fewer than two active participants, `422` no
valid matching under the hard restrictions, `503` draw persistence failure.
Matching failures use FastAPI's structured detail shape, for example
`{"detail":{"code":"matching_failed","message":"..."}}`.

Authentication: verified authentication is not implemented. The route checks
the current development identity against the event organizer. A failed draw
does not advance the event version or retain a draw record. The internal
assignment map is persisted in the draw repository but is never included in
this response.

### 3.10 Reveal a draw

**POST** `/api/v1/events/{event_id}/draws/{draw_version}/reveal`

Purpose: mark the latest eligible draw as revealed. This endpoint is
implemented. It does not return assignments or send notifications. It verifies
the stored assignment is complete, valid under the saved hard restrictions,
and matches the current active roster before changing the event state.

Request:

```json
{ "expected_draw_version": 1 }
```

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "draw_version": 1,
  "status": "revealed"
}
```

Statuses: `200`, `403` not organizer, `404` event not found, `409` requested
version is not latest, the event is in the wrong state, or the draw is missing
or invalid. A repeated request for the same valid revealed version returns the
same `200` response (idempotent). The previous proposed `202` plus
`notification_count` response was changed because notification delivery is not
part of this implementation. Structured failures use
`{"detail":{"code":"draw_not_revealable","message":"..."}}`.

Authentication: verified authentication is not implemented. The route checks
the configured development identity against the event organizer. The organizer
receives no assignments. Notification delivery is not implemented.

### 3.11 Fetch the current user's assignment

**GET** `/api/v1/events/{event_id}/assignments/me`

Purpose: return only the resolved participant's assigned recipient for the
current revealed version. This endpoint is implemented and accepts a temporary
development `user_id` query parameter.

Request JSON: none. Required query parameter during local development:
`user_id={development_user_id}`. Production must omit this client-controlled
parameter and derive identity from authentication.

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "draw_version": 1,
  "recipient": {
    "participant_id": "par_recipient",
    "display_name": "Taylor"
  }
}
```

Statuses: `200`, `403` caller is not an active participant or has withdrawn,
`404` event not found, `409` draw is not revealed or the latest stored draw is
missing/invalid.
Structured failures use `{"detail":{"code":"assignment_unavailable","message":"..."}}`.

Authentication: verified authentication is not implemented. The endpoint
resolves the supplied `user_id` to an active event participant and returns only
that participant's recipient. It does not accept a participant/giver selector
or draw-version selector. Because `user_id` is client supplied, it can be
forged; production must derive identity from a verified Cognito subject.
Organizers who are not active participants cannot use this endpoint to view
assignments. There is no normal API route for arbitrary or historical draws.

### 3.12 Withdraw a participant and recover

**POST** `/api/v1/events/{event_id}/participants/me/withdraw`

Purpose: withdraw the caller and invoke the workflow matching the event state.
This endpoint preserves the existing POST path. It supports before-draw
withdrawal and post-draw recovery. In local development, `user_id` is supplied
in the body until authenticated identity is available.

Request:

```json
{
  "user_id": "dev-user-123",
  "expected_draw_version": 2
}
```

`expected_draw_version` is optional before a draw and required after draw
generation. It prevents recovery against a stale draw.

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "participant_id": "par_current_user",
  "participant_status": "withdrawn",
  "scenario": "already_revealed",
  "previous_draw_version": 2,
  "draw_version": 3,
  "superseded_draw_version": 2,
  "active_participant_ids": ["par_1", "par_2", "par_3"],
  "active_participant_count": 3,
  "preserved_assignment_count": 2,
  "changed_assignment_count": 1,
  "changed_assignment_participant_ids": ["par_3"],
  "affected_participant_ids": ["par_1", "par_3", "par_current_user"],
  "notification_recipient_ids": ["par_3"],
  "previous_assignments_were_revealed": true,
  "previously_disclosed_assignments_cannot_be_undone": true
}
```

Response includes participant identifiers and counts, but no giver-to-recipient
pairs or assignment mapping. It omits recipient names, wishlist content, and
notification content. The caller cannot fetch another participant's assignment
from this response.

For pre-reveal recovery, `scenario` is `drawn_unrevealed`; the new version
returns to `drawn` and must be revealed before assignment retrieval. For
post-reveal recovery, `scenario` is `already_revealed`; the new version remains
revealed so participants can fetch current assignments. The previous revealed
version remains in history and is marked superseded. Its disclosure cannot be
undone. The response contains only IDs, counts, scenario, and state flags; it
never contains assignment pairs or recipient names. Notification candidates
are participant IDs only; delivery is not implemented.

Statuses: `200`, `404` event/participant not found, `409` stale version,
unsupported state, duplicate withdrawal without a matching retry, or fewer
than two remaining active participants, `422` no valid replacement matching,
`503` recovery persistence failure. A repeated request with the same user and
expected previous version replays its original metadata without creating
another draw.

Authentication: verified authentication is not implemented. Authorization is
scoped to the participant mapped from the supplied development `user_id`; this
value is forgeable. Production must derive identity from verified authentication.
If organizer-initiated removal is required, define a separate organizer route
and audit policy rather than allowing the organizer to impersonate a participant.

## 4. Pydantic models (proposed)

These are contract sketches for later Pydantic v2 models. Route-specific
responses can extend the shared models. `extra="forbid"` is recommended so
clients cannot smuggle unrecognized fields into authorization-sensitive calls.

```python
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

OpaqueId = Annotated[str, Field(min_length=1, max_length=128)]
MoneyAmount = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]

class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class EventStatus(StrEnum):
    OPEN = "open"
    DRAWN = "drawn"
    REVEALED = "revealed"
    CLOSED = "closed"

class ParticipantStatus(StrEnum):
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"

class Budget(APIModel):
    amount: MoneyAmount
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]

class CreateEventRequest(APIModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    budget: Budget
    join_deadline: datetime
    wishlist_deadline: datetime

class EventResponse(APIModel):
    event_id: OpaqueId
    name: str
    organizer_id: OpaqueId
    budget: Budget
    join_deadline: datetime
    wishlist_deadline: datetime
    status: EventStatus
    draw_version: int = Field(ge=0)
    created_at: datetime
    active_participant_count: int | None = Field(default=None, ge=0)

class JoinEventRequest(APIModel):
    # Temporary local API: replace user_id with verified auth identity.
    user_id: OpaqueId
    display_name: Annotated[str, Field(min_length=1, max_length=120)]

# Temporary local-only schema implemented before auth/invitation support:
class ParticipantJoinRequest(APIModel):
    user_id: OpaqueId  # Development only; production derives this from verified auth.
    display_name: Annotated[str, Field(min_length=1, max_length=120)]

class ParticipantResponse(APIModel):
    participant_id: OpaqueId
    event_id: OpaqueId
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    status: ParticipantStatus
    joined_at: datetime

class ParticipantListResponse(APIModel):
    items: list[ParticipantResponse]
    next_cursor: str | None

class ParticipantSettingsRequest(APIModel):
    # Development only; production derives identity from verified auth.
    user_id: OpaqueId

class PreferencesUpdateRequest(ParticipantSettingsRequest):
    preferred_giver_ids: list[OpaqueId] = Field(max_length=500)

class RestrictionsUpdateRequest(ParticipantSettingsRequest):
    forbidden_giver_ids: list[OpaqueId] = Field(max_length=500)
    forbidden_recipient_ids: list[OpaqueId] = Field(max_length=500)

class PreferencesResponse(APIModel):
    event_id: OpaqueId
    participant_id: OpaqueId
    preferred_giver_ids: list[OpaqueId]
    updated_at: datetime | None

class RestrictionsResponse(APIModel):
    event_id: OpaqueId
    participant_id: OpaqueId
    forbidden_giver_ids: list[OpaqueId]
    forbidden_recipient_ids: list[OpaqueId]
    updated_at: datetime | None

class WishlistItemCreate(APIModel):
    product_name: Annotated[str, Field(min_length=1, max_length=160)]
    description: Annotated[str, Field(max_length=1000)] | None = None
    estimated_price: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]

class WishlistSubmitRequest(APIModel):
    user_id: OpaqueId  # Development only; production derives this from verified auth.
    items: list[WishlistItemCreate] = Field(max_length=50)

class WishlistItem(APIModel):
    item_id: OpaqueId
    product_name: str
    description: str | None
    estimated_price: Decimal
    currency: str
    amazon_search_url: str

class WishlistRequest(APIModel):
    event_id: OpaqueId
    participant_id: OpaqueId
    submitted: bool
    items: list[WishlistItem]
    updated_at: datetime | None
    discovery: dict[str, str]

class DrawCreateRequest(APIModel):
    expected_draw_version: int = Field(ge=0)

class RevealRequest(APIModel):
    expected_draw_version: int = Field(ge=1)

class DrawResponse(APIModel):
    event_id: OpaqueId
    draw_version: int = Field(ge=1)
    status: Literal["drawn"] = "drawn"
    participant_count: int = Field(ge=2)
    reveal_eligible: bool
    generated_at: datetime

class RevealResponse(APIModel):
    event_id: OpaqueId
    draw_version: int = Field(ge=1)
    status: Literal["revealed"] = "revealed"

class AssignedRecipient(APIModel):
    participant_id: OpaqueId
    display_name: str

class AssignmentResponse(APIModel):
    event_id: OpaqueId
    draw_version: int = Field(ge=1)
    recipient: AssignedRecipient

class WithdrawalRequest(APIModel):
    user_id: OpaqueId  # Development only; production derives this from verified auth.
    expected_draw_version: int | None = Field(default=None, ge=0)

class RecoveryScenario(StrEnum):
    DRAWN_UNREVEALED = "drawn_unrevealed"
    ALREADY_REVEALED = "already_revealed"

class RecoveryResponse(APIModel):
    event_id: OpaqueId
    participant_id: OpaqueId
    participant_status: Literal["withdrawn"]
    scenario: Literal["drawn_unrevealed", "already_revealed"]
    previous_draw_version: int = Field(ge=1)
    draw_version: int = Field(ge=2)
    superseded_draw_version: int = Field(ge=1)
    active_participant_ids: list[OpaqueId]
    active_participant_count: int = Field(ge=2)
    preserved_assignment_count: int = Field(ge=0)
    changed_assignment_count: int = Field(ge=0)
    changed_assignment_participant_ids: list[OpaqueId]
    affected_participant_ids: list[OpaqueId]
    notification_recipient_ids: list[OpaqueId]
    previous_assignments_were_revealed: bool
    previously_disclosed_assignments_cannot_be_undone: bool

class ErrorResponse(APIModel):
    code: str
    message: str
    request_id: str
```

The service—not Pydantic alone—must enforce cross-field rules: deadlines in
order, participant IDs belong to the event, no self-targeting, event state,
organizer membership, draw version freshness, and authorization to view a
wishlist. Do not put full assignments into any general-purpose event, draw,
organizer, or recovery response model.

## 5. Routes, services, and matching algorithms

### Route layer

FastAPI routes should be thin. They parse Pydantic models, obtain the
authenticated user ID, call one service operation, translate domain errors to
HTTP status codes, and serialize only the route's response model. They must not
contain matching logic or construct assignments themselves.

### Service layer

Suggested service operations:

- `create_event(user_id, request)`
- `get_event(user_id, event_id)`
- `join_event(user_id, event_id, invitation_token)`
- `list_participants(user_id, event_id, cursor)`
- `set_restrictions(user_id, event_id, request)`
- `set_preferences(user_id, event_id, request)`
- `get_my_restrictions(user_id, event_id)` and
  `get_my_preferences(user_id, event_id)`
- `set_wishlist(user_id, event_id, request)`
- `get_my_wishlist(user_id, event_id)`
- `generate_draw(user_id, event_id, expected_version)`
- `reveal_draw(user_id, event_id, version)`
- `get_my_assignment(user_id, event_id)`
- `withdraw_self(user_id, event_id, expected_version, reason)`

Services enforce event state, participant ownership, invitation rules, deadline
rules, current draw version, and storage transaction boundaries. They translate
participant-oriented request fields into matching-layer participant IDs and
directed edges. They never return an unfiltered repository assignment map to a
route.

### Matching/recovery layer

The matching package remains pure. It accepts participant IDs, directed hard
forbidden pairs, and receiver-to-preferred-giver mappings. It returns an
assignment or raises `MatchingError`; recovery returns a `WithdrawalResult`.
It does not know about HTTP, Cognito, event ownership, databases, or messages.

Service call flow:

1. **Generate draw (implemented):** load the current active roster and private
   restrictions/preferences; call `generate_assignment(active_ids,
   forbidden_pairs, preferred_givers=...)`; independently validate; store the
   assignment in the internal draw repository and advance the event to status
   `drawn` with a compare-and-set version check. In-memory locks and rollback
   cover ordinary in-process failures, but this is not a durable transaction.
2. **Withdraw before draw (implemented):** retain the existing participant
   service behavior: mark the caller withdrawn and update the active count.
3. **Withdraw while drawn/unrevealed (implemented):** call
   `withdraw_before_reveal(..., previous_assignment=..., preferred_givers=...,
   draw_version=...)`; mark the old record superseded, retain it in history,
   and persist the new current version as reveal eligible.
4. **Reveal draw (implemented):** verify the event is on the latest `drawn`
   version, load the corresponding stored record, confirm its participant set
   matches the active roster, independently validate the assignment against
   stored hard restrictions, then transition event status to `revealed`. A
   repeated reveal for that same valid version returns the same success body.
5. **Withdraw after reveal (implemented):** call
   `recover_after_reveal(..., previous_assignment=..., preferred_givers=...,
   draw_version=...)`; the existing Hungarian solver prioritizes preserving
   valid assignments, then soft preference scores. Persist the next version as
   revealed, mark the previous record superseded without deleting history, and
   return changed/affected/notification-candidate IDs only. Previously revealed
   information cannot be made secret again. Notification delivery is not
   implemented.
6. **Fetch assignment (implemented):** resolve the current development
   `user_id` to an active participant, load only the event's latest revealed
   draw, validate the stored record, and return only that participant's
   assigned recipient ID and display name. Production must replace the
   supplied `user_id` with the verified authentication subject.

Matching and recovery failures map to `422` and do not commit a partial draw,
withdrawal, or recovery version. Durable deployments
must make the event version transition and draw record atomic with a database
transaction or a versioned write protocol using compare-and-swap. The current
in-memory implementation cannot guarantee recovery from process termination
between repository operations.

## 6. Security and privacy rules

1. **Own assignment only:** `/assignments/me` has no giver/participant selector
   and returns the row for the participant resolved from the caller identity.
   Currently that identity is a forgeable development `user_id`; production
   must derive it from the verified authentication subject.
2. **Organizer privacy:** organizer rights cover event administration, not
   participants' assignments, preferences, restrictions, or wishlists. An
   organizer who is also a participant may retrieve only their own assignment.
3. **Latest version only:** reveal is a state transition that checks the event's
   current draw version. Superseded versions are not revealable. Normal
   assignment retrieval has no version parameter and queries only the latest
   revealed version.
4. **No historical assignment endpoint:** old draw versions may be retained in
   protected audit storage, but normal APIs never return them. Any later audit
   feature needs a separate security review and must not expose assignment
   mappings to the organizer by default.
5. **Notification privacy:** queue jobs address participant IDs. Notification
   content must not contain recipient IDs, recipient names, wishlists, or the
   assignment map. Resolve the recipient name only inside the authorized
   participant-facing assignment page/API.
6. **Private source data:** event detail and participant listing responses do
   not include restrictions, preferences, or wishlists. Logs and traces must
   redact invitation tokens, JWTs, wishlist text, and assignments.
7. **Wishlist ownership:** wishlist submit/retrieval must resolve the caller to
   an active participant and access only that participant's record. The current
   development `user_id` body/query value is forgeable and is not an
   authorization credential; real privacy enforcement requires verified auth.
8. **Preference/restriction ownership:** settings routes return only the
   participant resolved from the supplied development `user_id`. This is
   temporary scoping, not secure authentication: another client can forge that
   value until verified identity is integrated. References must be active
   participants in the same event; private settings are never part of roster
   responses.
9. **Draw atomicity:** enforce version checks and unique giver/recipient
   constraints in storage. Never reveal a draw that is only partially written.
10. **Opaque IDs and rate limits:** use non-sequential IDs where practical;
   apply rate limits to invitation, draw, reveal, withdrawal, and assignment
   endpoints. Return non-enumerating `404` behavior where event membership
   itself is sensitive.

## 7. Assumptions and unresolved decisions

- Event roles are currently organizer and participant. There is no separate
  co-organizer or moderator role.
- Current join uses a temporary body `user_id`; production join should use a
  verified identity and an invitation token. Decide whether invitation links
  are single-use, expiring, revocable, and transferable.
- Authentication is planned around Cognito JWTs, but claim mapping and account
  linking are not implemented.
- The proposed event states are `open`, `drawn`, `revealed`, and `closed`.
  Decide how deadlines transition state and whether a revealed event can later
  be closed while assignment retrieval remains available.
- Restriction and preference edits freeze after draw generation. Decide whether
  the organizer can reopen a draw before reveal and how that action is audited.
- A participant can currently read their own wishlist before reveal. A future
  assignment endpoint may expose the assigned recipient's wishlist after
  reveal. Confirm whether that timing and access rule are desired.
- Withdrawal is self-service. Decide whether organizers can remove another
  participant and whether they need to provide a reason.
- The current recovery functions return full assignment maps to trusted callers.
  Decide which service boundary is trusted and ensure route code receives only
  privacy-filtered metadata.
- Recovery metadata uses `affected_participant_ids` for withdrawn users and
  endpoints of changed assignment edges; notification candidates are active
  givers whose recipient changed. Confirm these semantics before implementing
  messaging.
- `draw_version` starts at zero and increments for each generated/recovered
  draw. A repeated post-draw withdrawal with the original expected version
  replays its saved metadata; other duplicate or stale requests return `409`.
- Decide retention and access policy for revealed draw history, audit events,
  withdrawn participant data, and deleted accounts.
- Budget amount/currency policy, supported currencies, invitation limits,
  wishlist limits, pagination shape, and event deletion are provisional.
- Notification delivery and retry semantics are intentionally deferred. Future
  jobs must be idempotent and must not include recipient names.
