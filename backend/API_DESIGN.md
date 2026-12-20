# Secret Santa, Sorted — Backend API Design

This document defines the business HTTP contract. The current FastAPI app
implements health, event, participant, wishlist, preference, restriction,
draw-generation, reveal, own-assignment retrieval, and participant withdrawal/
recovery endpoints. My Events membership listing and invitation-code management
are also implemented. Events, Participants, Invitations, Draws, Assignments, reveal state,
recovery metadata, Wishlists, Preferences, and Restrictions can use DynamoDB
repositories. Draw-time settings are also captured in the draw version for
recovery. The existing Cognito User Pool and app client are configured in
`ap-south-1`; the SPA uses OIDC authorization code + PKCE for managed email/password sign-in,
and FastAPI verifies Cognito access JWTs. A full live SPA-to-API check remains
pending. Notification delivery is not implemented. The `SantaBridgeCore` table is
provisioned in `ap-south-1`; API hosting and other AWS integrations are not deployed.

## 1. Current backend and matching interfaces

The current backend contains the framework-independent `app/matching/`
package and FastAPI routes for health, events, participants, wishlists,
participant preferences/restrictions, draw generation/reveal, own-assignment
retrieval, and participant withdrawal/recovery. Event, participant, draw,
wishlist, and settings repositories are selectable between in-memory and
DynamoDB implementations. Authentication validates Cognito access tokens from
the configured User Pool. Authenticated profile, saved-address, event privacy,
member-contact, and assigned-recipient delivery-address APIs are implemented;
their private records use the `SantaBridgePrivate` repository.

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


### Event, Participant, Draw, Wishlist, and Settings persistence configuration (implemented)

Existing Event and Participant response shapes remain unchanged; joining now
requires a valid invitation code. `STORAGE_BACKEND=memory` (default) selects the existing
in-memory adapters. `STORAGE_BACKEND=dynamodb` selects DynamoDB adapters for
Events, Participants, Draws, Wishlists, and Preferences/Restrictions; they share `DYNAMODB_TABLE_NAME` (default
`SantaBridgeCore`) and use `AWS_REGION` (default `ap-south-1`) plus optional
`DYNAMODB_ENDPOINT_URL`. Credentials use boto3's standard provider chain; no
keys are embedded in code. Participant join writes the member row, duplicate
membership guard, participant-ID lookup, and event active-count increment in
one conditional transaction. Draw headers, assignment rows, version state,
recovery metadata, wishlists, preferences, and restrictions also persist.
Wishlist and settings writes condition-check an open event and active membership.
Hard restrictions and soft preferences used by a draw are captured in its
version record so recovery retains those rules.

## 1A. Cognito authentication (frontend OIDC and backend verification)

The existing Cognito User Pool is `ap-south-1_Iba53vHv3` in `ap-south-1` and
the SPA app client is `6htvh13alk1fjbsdi0utrdf80r`. The current pool settings
were live-verified: `PASSWORD` is the only first-auth factor, email is the only
auto-verified attribute, and verified email is the only account-recovery
method. Cognito managed login owns signup, email verification, password login,
and password recovery. Passwords and verification codes do not pass through
SantaBridge APIs.

The React SPA uses OIDC authorization code grant with PKCE. The OIDC library
creates a verifier/challenge pair, exchanges the returned code using the
verifier, and stores the session in browser session storage. Protected FastAPI
calls send the Cognito **access token** as a bearer token; the ID token is not
used for API authorization, and clients do not send a trusted `user_id`.
FastAPI validates JWT signature, issuer, expiry, `token_use=access`, and
app-client ID, then services use the verified `sub`.

| Method and URL | Purpose | Request | Response |
|---|---|---|---|
| Cognito managed login `/oauth2/authorize` | Sign in with email and password, or choose signup/password recovery | OIDC authorization-code request with PKCE, `openid email profile` scopes | Redirect to `http://localhost:5173/` with a one-time authorization code; the SPA completes the code exchange |
| Cognito managed signup / forgot-password | Register with email and password, verify email, or recover a password | Entered only on the Cognito-hosted page | Cognito emails a verification or reset code; no SantaBridge API receives the password or code |
| GET `/api/v1/auth/me` | Verify bearer token and return minimal identity | Bearer access token; no JSON body | `{ "sub": "verified-cognito-sub" }` |
| POST `/api/v1/auth/me/email` | Change signed-in user's email and request verification | `{ "email": "asha@example.com" }` | 202 verification-requested message |
| POST `/api/v1/auth/me/email/verify` | Confirm the updated email | `{ "code": "123456" }` | Verification message |

The existing pool retains both `email` and `phone_number` as immutable
username attributes; only the first-auth factor is password. SMS OTP routes
are disabled, but Cognito may still accept a phone identifier with a password.
Changing to an email-only identifier requires a new pool and user migration.
There are no backend SMS registration or login endpoints. Registration,
password login, verification, recovery, and logout are handled by Cognito
managed login and OIDC. Email-management and `/auth/me` endpoints require a
valid access token. Existing
optional `user_id` request properties remain only for transition compatibility;
routes replace them with the verified `sub` before calling business services.
For protected business operations, event reads and rosters require an active
member or organizer; draw and reveal require the organizer; own wishlist,
settings, assignment, and withdrawal use only the caller's active membership.

Configure the backend with `COGNITO_USER_POOL_ID=ap-south-1_Iba53vHv3`,
`COGNITO_APP_CLIENT_ID=6htvh13alk1fjbsdi0utrdf80r`, and `AWS_REGION=ap-south-1`.
The frontend configuration is in `frontend/.env.example`. The app client must
allow authorization-code grant and the localhost callback/logout URL. It must
be a public SPA client with no client secret; confirm this in the Cognito
console before relying on browser code exchange. If it has a secret, do not
expose or paste it; configure a public app client for the SPA. The owner reports
the owner has confirmed live Cognito email delivery and browser redirect, but
this repository has not completed a full local SPA login followed by a live
bearer-token request to `/api/v1/auth/me`.
JWT signature and claim checks have automated signed-token tests. See
[ROADMAP](../docs/ROADMAP.md).

## 2. API conventions

- Base path: `/api/v1`.
- JSON request/response bodies use `snake_case`.
- IDs are opaque strings. Display names are separate fields and must not be
  substituted for IDs in authorization checks.
- Timestamps are ISO 8601 UTC strings.
- Authentication is a Cognito bearer access JWT. The verified `sub` is used as
  the internal user identity; client-supplied user IDs do not determine identity.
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
deadline/budget combination, `429` rate limited, `503` when configured AWS
deadline schedules cannot be prepared (the event is not persisted in that
case).

In DynamoDB deployment, future join and wishlist deadlines also receive
one-time EventBridge Scheduler entries. They record idempotent deadline
milestones only; the APIs continue to enforce deadline timestamps directly,
and the automation does not close the event or initiate a draw. In-memory
development does not create AWS schedules.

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
Invitees use a separate limited preview endpoint described below.

### 3.3 Preview event details by event ID (limited preview)

**GET** `/api/v1/events/{event_id}/invite`

Purpose: let an authenticated user who has not joined inspect the basic details
needed to decide whether to join. This endpoint is separate from member-only
event detail retrieval.

Request JSON: none.

Response `200` includes only `event_id`, `name`, `budget`, `join_deadline`,
`status`, and `active_participant_count`. It omits organizer identity, wishlist
deadline, draw version, and all participant-private data.

Statuses: `200`, `401` unauthenticated, `404` unknown event.

Authentication: Cognito bearer token required. Authorization: any authenticated
user with the opaque event ID may view this limited preview. This route does not
grant membership or join eligibility; use the invitation-code resolve route.

### 3.4 Join an event

**POST** `/api/v1/events/{event_id}/join`

Purpose: join an open event before its join deadline using an unexpired,
unrevoked invitation. Authentication is required. The service uses the
verified Cognito `sub`; caller-supplied identity is not accepted.

Request:

```json
{ "code": "one-time-returned-high-entropy-code", "display_name": "Sam" }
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

Statuses: `201`, `401` missing or invalid access token, `404` invalid, expired,
revoked, mismatched-event invitation or unknown event, `409` already joined or
event not open, `410` event join deadline passed, `422` invalid request.

Authentication: Cognito access token required. A user may have only one
participant record per event. Membership and active count are written
atomically with a final invitation validity check in DynamoDB mode.

### 3.4A Resolve an invitation code

**POST** `/api/v1/invitations/resolve`

Request: `{ "code": "..." }`. The response includes only event ID, name,
budget, join deadline, status, and active participant count. It does not return
organizer identity or private data. Authentication is required; a code is not
an identity credential. Invalid, expired, revoked, or unavailable codes return
the same `404` response. The verified subject is limited to 30 attempts per
minute; excess requests return `429` with a `Retry-After` header.

### 3.4B Create, list, and revoke invitation codes

**POST** `/api/v1/events/{event_id}/invitations` (organizer only)

Request: `{ "expires_in_hours": 168 }`; allowed range is 1–720 hours, default
168. The server caps code expiry at the event's join deadline. Response `201`:
`{ "invitation_id": "inv_...", "event_id": "evt_...",
"code": "...", "expires_at": "..." }`. The high-entropy code is returned
only once; only its SHA-256 digest is persisted. Codes are reusable until
expiry or organizer revocation. Creation is limited to 5 requests per organizer
per hour; revocation is limited to 10 per organizer per hour. Rate limits are
keyed by a hash of the verified Cognito subject and persist in the Core table.
Excess requests return `429` with `Retry-After`. There is no per-IP limit or
invitation use-count cap.

**GET** `/api/v1/events/{event_id}/invitations` (organizer only)

Returns `200 { "items": [...] }`, ordered newest first. Each item contains
`invitation_id`, `event_id`, `created_at`, `expires_at`, and `status`, where
status is `active`, `expired`, `revoked`, or `unavailable` (the event no longer
accepts joins). The endpoint returns metadata only: it never returns the raw
code or its stored digest. Non-organizers receive
`403`; an unknown event returns `404`. DynamoDB uses the event's
`INVITATION#` sort-key prefix and projects only the metadata fields.

```json
{
  "items": [
    {
      "invitation_id": "inv_example",
      "event_id": "evt_example",
      "created_at": "2026-12-19T12:00:00Z",
      "expires_at": "2026-12-26T12:00:00Z",
      "status": "active"
    }
  ]
}
```

**DELETE** `/api/v1/events/{event_id}/invitations/{invitation_id}` (organizer
only) returns `{ "invitation_id": "...", "event_id": "...", "status":
"revoked" }`. Non-organizers receive `403`; missing/inactive codes receive
`404`. DynamoDB conditionally checks validity in the membership transaction,
so a concurrently revoked code cannot complete a new join. A caller is limited
to 10 join attempts per minute across invitation codes.

### 3.4C List my event memberships

**GET** `/api/v1/events/me`

Returns `{ "items": [...] }` for the verified Cognito `sub` only. Items include
event name, budget, status/version/deadlines/count and a `role` of `organizer`,
`member`, or `organizer_and_member`. Participant ID, membership status, display
name, and join time are null for organizer-only events. No other participant's
private input or assignment is returned. Empty result is `200` with an empty
array. DynamoDB queries `USER#{sub}` for both membership and owned-event sort
key prefixes, with no table scan. The safe index-backfill script is documented
in [DATABASE_DESIGN.md](../DATABASE_DESIGN.md); live backfill status is tracked
in [ROADMAP.md](../docs/ROADMAP.md).

Example response:

```json
{
  "items": [
    {
      "event_id": "evt_example",
      "name": "Winter Gift Exchange",
      "budget": { "amount": "1500.00", "currency": "INR" },
      "status": "open",
      "draw_version": 0,
      "join_deadline": "2026-12-20T18:00:00Z",
      "wishlist_deadline": "2026-12-22T18:00:00Z",
      "active_participant_count": 4,
      "role": "organizer_and_member",
      "participant_id": "par_example",
      "participant_status": "active",
      "display_name": "Anirban",
      "joined_at": "2026-12-19T10:00:00Z"
    }
  ]
}
```

For organizer-only events the four participant fields are `null` and `role` is
`organizer`. The endpoint requires a Cognito access token; clients must not
send a `user_id` to select whose memberships are returned.

### 3.5 List participants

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
It returns roster fields only and omits `user_id` and private data.

### 3.6 Submit and retrieve hard restrictions

**PUT** `/api/v1/events/{event_id}/participants/me/restrictions`

Purpose: replace the caller's restrictions. `forbidden_giver_ids` means people
from whom this participant does not want to receive; each becomes
`giver_id -> current_participant_id`. `forbidden_recipient_ids` means people
the caller does not want to gift; each becomes
`current_participant_id -> recipient_id`.

PUT request (legacy `user_id` is optional and ignored):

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

`GET /api/v1/events/{event_id}/participants/me/restrictions` returns the
caller's own lists; if none were submitted, both lists are empty.

Statuses: `200`, `403` caller is not active in the event, `404` event not
found, `409` event is not open, `422` invalid or non-active referenced
participant.

Authentication: Cognito access token required. The service maps
`forbidden_giver_ids` to `(giver_id, current_participant_id)` and
`forbidden_recipient_ids` to `(current_participant_id, recipient_id)`. Responses
contain only the caller's settings.

### 3.7 Submit and retrieve soft preferences

**PUT** `/api/v1/events/{event_id}/participants/me/preferences`

Purpose: replace preferred giver IDs. These are soft preferences only.

PUT request (`user_id` is legacy and ignored if present):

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

`GET /api/v1/events/{event_id}/participants/me/preferences`
returns the caller's own preferred giver list; if no preferences were
submitted, the list is empty. PUT replaces the list.

Statuses: `200`, `403` caller is not active in the event, `404` event not
found, `409` event is not open, `422` duplicate, self, cross-event, or inactive
giver ID.

Authentication: Cognito access token required. A preference becomes a soft
giver-to-recipient score. It cannot enable a self or
forbidden edge because the matching engine builds candidates from hard
constraints independently. Responses contain only the caller's preferences.

### 3.8 Submit or update a wishlist

**POST** `/api/v1/events/{event_id}/wishlist`

Purpose: replace the caller's own wishlist. Cognito access token is required;
an optional legacy `user_id` field is ignored.

Request:

```json
{
  "user_id": "dev-user-123",
  "items": [
    {
      "product_name": "Steel bottle",
      "description": "One litre, blue",
      "estimated_price": 700.00,
      "max_preferred_price": 800.00,
      "product_url": "https://www.amazon.in/dp/B012345678"
    }
  ]
}
```

`items` may be empty and may contain up to 50 gift ideas. `product_name` is the
only required gift field. `description`, participant-provided `estimated_price`,
`max_preferred_price`, and a selected Amazon India product URL are optional.
Prices, when supplied, must be positive decimal amounts with at most two decimal
places. `product_url`, if supplied, must be an HTTPS Amazon.in product page.
Item currency is inherited from the event and is not accepted from the client.
The search URL caps results at the lower of the event budget and the item's
`max_preferred_price`, when present.

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "participant_id": "par_opaque",
  "submitted": true,
  "items": [
    {
      "item_id": "wli_opaque",
      "product_name": "Steel bottle",
      "description": "One litre, blue",
      "estimated_price": "700.00",
      "max_preferred_price": "800.00",
      "currency": "INR",
      "amazon_search_url": "https://www.amazon.in/s?k=Steel+bottle&rh=p_36%3A0-80000",
      "product_url": "https://www.amazon.in/dp/B012345678",
      "amazon_asin": null,
      "image_url": null
    }
  ],
  "updated_at": "2026-12-01T12:00:00Z",
  "discovery": {
    "title": "Find other items?",
    "search_query": "gift ideas",
    "amazon_search_url": "https://www.amazon.in/s?k=gift+ideas&rh=p_36%3A0-100000",
    "max_price": "1000.00"
  }
}
```

Search URLs are safely encoded Amazon.in links with the event budget applied as
the maximum price; an item's lower preferred maximum further tightens that
filter. A participant may also save a specific HTTPS Amazon.in product URL.
There is currently no eligible/configured Amazon catalog API integration, so
the backend does not fetch or fabricate product titles, prices, images, ratings,
or availability. `image_url` and `amazon_asin` are nullable selection metadata
reserved for real catalog data; the current manual flow returns them as null
unless an ASIN is explicitly supplied. `estimated_price` remains an unverified
participant estimate.

Statuses: `200`, `403` caller is not an active participant, `404` event not
found, `409` event is not open or the wishlist deadline has passed, `422`
invalid title, price, Amazon product URL, or request shape.

Authentication: Cognito access token required. The service checks that the
verified subject maps to an active participant in this event.

### 3.9 Retrieve my wishlist

**GET** `/api/v1/events/{event_id}/wishlist/me`

Purpose: retrieve only the caller's own wishlist using the verified Cognito
subject. If no wishlist
has been submitted, return `200` with `submitted: false`, `items: []`, and
`updated_at: null`. Search discovery information is still returned.

Authentication: Cognito access token required. Authorization is enforced against the
event's participant repository. The
response never accepts a participant ID and never returns another participant's
wishlist. A missing/inactive participant receives `403`; an unknown event gets
`404`.

### 3.10 Generate a draw

**POST** `/api/v1/events/{event_id}/draws`

Purpose: generate and persist a new private assignment version. The endpoint
uses the selected repository. Its response contains draw metadata only, never
assignments. Only the authenticated event organizer may call it.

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

Authentication: Cognito access token required. The route checks the verified
subject against the event organizer. A failed draw
does not advance the event version or retain a draw record. The internal
assignment map is persisted in the draw repository but is never included in
this response.

### 3.11 Reveal a draw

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

Authentication: Cognito access token required. The route checks the verified
subject against the event organizer. The organizer
receives no assignments. Notification delivery is not implemented.

### 3.12 Fetch the current user's assignment

**GET** `/api/v1/events/{event_id}/assignments/me`

Purpose: return only the resolved participant's assigned recipient for the
current revealed version. Cognito access token is required.

Request JSON: none. No participant or user selector is accepted.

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

Authentication: Cognito access token required. The endpoint resolves the
verified subject to an active event participant and returns only that
participant's recipient. It does not accept a participant/giver selector or
draw-version selector.
Organizers who are not active participants cannot use this endpoint to view
assignments. There is no normal API route for arbitrary or historical draws.

### 3.13 Fetch the current user's recipient's wishlist

**GET** `/api/v1/events/{event_id}/assignments/me/wishlist`

Purpose: let a giver shop for the one person they drew. Runs the same
authorization and current-version checks as the own-assignment endpoint, then
returns that recipient's saved wishlist. Cognito access token is required.

Request JSON: none. No participant, recipient or user selector is accepted, so
a caller can only ever read the wishlist of their own current recipient.

Response `200`:

```json
{
  "event_id": "evt_opaque",
  "draw_version": 2,
  "recipient_participant_id": "par_recipient",
  "recipient_display_name": "Taylor",
  "submitted": true,
  "items": [
    {
      "item_id": "wli_opaque",
      "product_name": "Wool scarf",
      "description": null,
      "estimated_price": "1200",
      "currency": "INR",
      "amazon_search_url": "https://www.amazon.in/s?k=Wool+scarf"
    }
  ],
  "updated_at": "2026-12-19T10:00:00Z",
  "discovery": {
    "title": "Find other items?",
    "amazon_search_url": "https://www.amazon.in/s?k=gift+ideas",
    "search_query": "gift ideas"
  }
}
```

If the recipient saved nothing, `submitted` is `false` and `items` is empty.
After a dropout recovery the endpoint follows the new current draw, so a giver
whose recipient changed sees the new person's list. A withdrawn member's
wishlist is never returned. The response carries no user IDs.

Statuses: `200`, `403` caller is not an active participant, `404` event not
found, `409` draw is not revealed or the current assignment is invalid.

### 3.14 Withdraw a participant and recover

**POST** `/api/v1/events/{event_id}/participants/me/withdraw`

Purpose: withdraw the caller and invoke the workflow matching the event state.
This endpoint preserves the existing POST path. It supports before-draw
withdrawal and post-draw recovery. Cognito access token is required; any legacy
`user_id` body field is ignored.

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

Authentication: Cognito access token required. Authorization is scoped to the
participant mapped from the verified subject.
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
    code: Annotated[str, Field(min_length=32, max_length=128)]
    display_name: Annotated[str, Field(min_length=1, max_length=120)]

class ParticipantJoinRequest(APIModel):
    code: Annotated[str, Field(min_length=32, max_length=128)]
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
    user_id: OpaqueId | None = None  # Legacy input; ignored by routes.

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
    estimated_price: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)] | None = None
    max_preferred_price: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)] | None = None
    product_url: str | None = None  # HTTPS Amazon.in product page only.
    amazon_asin: str | None = None

class WishlistSubmitRequest(APIModel):
    user_id: OpaqueId | None = None  # Legacy input; ignored by routes.
    items: list[WishlistItemCreate] = Field(max_length=50)

class WishlistItem(APIModel):
    item_id: OpaqueId
    product_name: str
    description: str | None
    estimated_price: Decimal | None
    max_preferred_price: Decimal | None
    currency: str
    amazon_search_url: str
    product_url: str | None
    amazon_asin: str | None
    image_url: str | None  # Null until genuine catalog API data is available.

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
    user_id: OpaqueId | None = None  # Legacy input; ignored by routes.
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
   forbidden_pairs, preferred_givers=...)`; independently validate; stage a
   draw header and one conditional assignment row per giver; verify the exact
   giver set/count; then conditionally publish the version and event pointer.
   DynamoDB mode uses a conditional transaction; memory mode retains its
   in-process lock/rollback behavior.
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
   `user_id` to an active participant, verify the latest revealed draw header
   and active roster, read only that giver's assignment row, validate that the
   recipient is active and the edge is neither self nor forbidden, and return
   that recipient's ID and display name. The full mapping was validated before
   publication. Production must replace supplied `user_id` with the verified
   authentication subject.

Matching and recovery failures map to `422` and do not publish a partial draw
or recovery version. DynamoDB recovery stages assignment rows, then atomically
updates the event version/count, participant withdrawal status, new/old draw
state, and safe recovery record. Caught failures trigger best-effort cleanup.
If the process stops before cleanup, incomplete staging stays unreadable and
can be removed by an explicit maintenance operation after its 24-hour expiry;
cleanup is not automatically scheduled. DynamoDB transactions remain small (2 actions for
draw publication, 2 for reveal, and 5 for recovery), independent of participant
count. Memory mode does not provide multi-process or restart guarantees.

## 6. Security and privacy rules

1. **Own assignment only:** `/assignments/me` has no giver/participant selector
   and returns the row for the participant resolved from the caller identity.
   Identity is derived from the verified Cognito access-token `sub`. The
   existing pool is configured; a live SPA-to-protected-API verification run is pending.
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
7. **Wishlist ownership:** wishlist submit/retrieval resolves the verified
   Cognito subject to an active participant and accesses only that participant's
   record. Legacy `user_id` request fields do not determine identity.
8. **Preference/restriction ownership:** settings routes return only the
   participant resolved from the verified Cognito subject. References must be active
   participants in the same event; private settings are never part of roster
   responses.
9. **Draw atomicity:** enforce version checks and unique giver/recipient
   constraints in storage. Never reveal a draw that is only partially written.
10. **Opaque IDs and rate limits:** use non-sequential IDs where practical;
   apply rate limits to invitation, draw, reveal, withdrawal, and assignment
   endpoints. Return non-enumerating `404` behavior where event membership
   itself is sensitive.

## 6A. Profile, address, and privacy APIs (implemented)

Cognito owns credentials, email verification, password recovery, and immutable
identity. The SPA supports branded email/password screens using Cognito SRP and
keeps the existing hosted authorization-code + PKCE path. FastAPI validates the
access JWT. Profile routes also require `X-Cognito-ID-Token`; the server verifies
its signature, issuer, app-client audience, `token_use=id`, verified email claim,
and matching `sub`. No client-supplied user ID is accepted as identity. Phone
numbers are user-entered and explicitly marked unverified.

### Profile onboarding

**GET** `/api/v1/users/me/profile` returns the caller's profile, with trusted
email from the verified Cognito ID token. For a first-time user, example:

```json
{
  "email": "asha@example.com", "email_verified": true,
  "full_name": null, "mobile_number": null, "mobile_verified": false,
  "onboarding_complete": false, "onboarding_required": true,
  "created_at": null, "updated_at": null
}
```

**PUT** `/api/v1/users/me/profile` accepts `{ "full_name": "Asha Sen",
"mobile_number": "+919876543210" }` and returns the same response shape with
profile timestamps. Name is 1–120 characters; mobile is E.164 format. Email,
verification flags, and Cognito `sub` cannot be set in the request. Profile is
keyed by the verified `sub`. Statuses: `200`, `401`, `403` for an unverified or
missing Cognito email, `422` invalid input.

### Saved addresses

**GET/POST** `/api/v1/users/me/addresses`; **PUT/DELETE**
`/api/v1/users/me/addresses/{address_id}`. The authenticated owner is the only
caller allowed to use these routes. POST/PUT body:

```json
{
  "label": "Home", "recipient_name": "Asha Sen",
  "address_lines": ["10 Example Road", "Flat 2"],
  "city": "Kolkata", "state": "West Bengal", "postal_code": "700001",
  "country_code": "IN", "is_default": true
}
```

PUT also requires `expected_version` (positive integer). `GET` returns
`{ "items": [<AddressResponse>] }`; create returns `201 AddressResponse`,
update returns `200 AddressResponse`, delete returns `204`. Address responses
include opaque ID, all address fields, default flag, version, and timestamps,
but no email or phone. Address lines are limited to 1–3 entries; country code
is two uppercase letters. `404` for an unknown or non-owned ID; `409` for a
stale version or delete while an active consent still selects that address;
`422` for invalid input. Editing increments the address version; consent pinned
to an old version becomes ineffective and must be explicitly granted again.

### Event-specific consent

**GET/PUT** `/api/v1/events/{event_id}/participants/me/privacy`. Both permissions
default to `false`. PUT requires the caller's current revision:

```json
{
  "share_phone": true, "share_address": true,
  "selected_address_id": "addr_opaque", "expected_revision": 0
}
```

When `share_address` is false, `selected_address_id` must be null. The response
shape is `{ "event_id": "evt_opaque", "share_phone": true,
"share_address": true, "selected_address_id": "addr_opaque",
"consent_address_version": 1, "revision": 1, "changed_at": "..." }`.
The selected address ID is visible only to its owner. Enable requires an
onboarded active event participant and an address owned by that user. PUT with
false revokes immediately. Statuses: `200`, `401`, `403` non-active member,
`404` event missing, `409` stale revision, missing onboarding or invalid owned
address, and `422` invalid request. Organizers do not edit another member's
consent.

### Consented phone view

**GET** `/api/v1/events/{event_id}/participants/{participant_id}/contact`
returns `{ "event_id": "evt_opaque", "participant_id": "par_opaque",
"display_name": "Asha Sen", "mobile_number": "+919876543210",
"mobile_verified": false }`. If target consent is off or no profile phone is
available, `mobile_number` is null. Caller and target must both be active in
the same event. The organizer has no bypass. Roster responses never include
phone. Statuses: `200`, `401`, `403` caller/target membership denied, `404`
event missing.

### Delivery address for the current giver

**GET** `/api/v1/events/{event_id}/assignments/me/delivery-address` returns the
current recipient's consented address only after reveal. Example:

```json
{
  "event_id": "evt_opaque", "draw_version": 3,
  "recipient": { "participant_id": "par_recipient", "display_name": "Asha Sen" },
  "delivery_address": {
    "address_id": "addr_opaque", "label": "Home", "recipient_name": "Asha Sen",
    "address_lines": ["10 Example Road"], "city": "Kolkata",
    "state": "West Bengal", "postal_code": "700001", "country_code": "IN",
    "is_default": true, "version": 1, "created_at": "...", "updated_at": "..."
  }
}
```

Only the active current giver in the latest revealed version can retrieve it;
the recipient must still be active and have consent pinned to the current owned
address version. Organizer status alone grants no access. Reads use a
cross-table `TransactGetItems` snapshot. Recovery/version publication or
withdrawal immediately denies the previous giver after the new version/status
is committed. No phone, email, assignment map, or other saved address is
included. Statuses: `200`, `401`, `403` non-member/no consent/withdrawn target,
`404` event missing, `409` draw not revealed or assignment unavailable.
Previously viewed data cannot be recalled.

### Persistence details and limitations

`SantaBridgePrivate` stores `PK=USER#{cognito_sub}, SK=PROFILE`,
`PK=USER#{cognito_sub}, SK=ADDRESS#{address_id}`, and
`PK=USER#{cognito_sub}, SK=EVENT#{event_id}#PRIVACY`. This table is configured
in `ap-south-1`, on-demand, string PK/SK, AWS-managed DynamoDB encryption.
Memory repositories remain available. AWS IAM has not yet been separated into
least-privilege application roles; this is not a production deployment. There
is no consent audit-history entity or notification delivery yet.

### Sensitive endpoint authorization matrix

| Endpoint/data | Required principal and checks | Explicitly denied |
|---|---|---|
| Own profile and saved addresses | Verified Cognito `sub` maps to the owner | Other users, organizers, and event participants cannot browse them |
| Event roster | Active member or organizer, depending on event route policy | Phone, address, wishlist, preferences/restrictions, and assignment fields |
| Member profile phone | Active caller and active target in same event; target verified phone plus event consent | Organizer role alone, non-member, withdrawn target, target without consent |
| Own privacy/consent update | Active membership mapped to caller; for address, selected address owned by same user | Organizer editing on behalf of participant; arbitrary participant IDs |
| Own wishlist/settings | Active caller mapped to own event membership | Other participant's private input |
| Own assignment | Active caller; latest revealed version; own giver row | Organizer-wide map, arbitrary participant selector, historical version |
| Recipient delivery address | Active current giver, latest revealed assignment, active recipient, current explicit consent, recipient-owned selected address | Organizer role alone, former giver after recovery, any other event member, phone/email |
| Draw/reveal | Organizer identity and expected event version | Assignment mapping or private participant data in response |

Authorization is evaluated by backend services, never by UI hiding. Sensitive
reads use canonical base-table records rather than eventually consistent GSI
results. See [DATABASE_DESIGN.md](../DATABASE_DESIGN.md) for key patterns and
transaction rules.

### Proposed Pydantic model sketches

```python
class PhoneSharingUpdate(APIModel):
    phone_visible_to_members: bool

class DeliveryAddressSharingUpdate(APIModel):
    share_delivery_address: bool
    selected_address_id: OpaqueId | None

class EventPrivacyResponse(APIModel):
    event_id: OpaqueId
    phone_visible_to_members: bool
    share_delivery_address: bool
    selected_address_id: OpaqueId | None  # owner-facing only
    revision: int

class MemberProfileResponse(APIModel):
    participant_id: OpaqueId
    display_name: str
    phone_number: str | None

class UserAddressCreate(APIModel):
    label: str
    recipient_name: str
    address_lines: list[str]
    locality: str
    region: str | None
    postal_code: str
    country_code: str
```

These are design sketches, not implemented Pydantic models. Address schemas
must impose country-aware validation and maximum sizes before implementation.

## 7. Assumptions and unresolved decisions

- Event roles are currently organizer and participant. There is no separate
  co-organizer or moderator role.
- Current join uses a temporary body `user_id`; production join should use a
  verified identity and an invitation token. Decide whether invitation links
  are single-use, expiring, revocable, and transferable.
- Authentication uses Cognito access-token JWT validation. Profile endpoints
  additionally validate the Cognito ID token to obtain the verified email. Old
  development records keyed by manually entered IDs are not automatically
  linked to Cognito subjects.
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
