# Development Roadmap

This roadmap records repository evidence separately from future work. Statuses
refer to code currently present, not the original project vision.

| Phase | Status | Evidence / remaining work | Dependencies |
|---|---|---|---|
| 1. Core matching engine | **Completed** | `constraints.py`, `graph_builder.py`, augmenting-path matching and `validator.py`; tests in `test_matching.py` | None |
| 2. Preference-aware matching | **Completed** | `preference_scorer.py`, Hungarian weighted matching, seeded tests | Phase 1 |
| 3. Dropout recovery | **Completed** | Three pure flows, version/count/affected metadata, recovery tests | Phases 1–2 |
| 4. Backend development | **In Progress** | Health, event/participant, My Events, invitation create/list/resolve/join/revoke, wishlist, preference/restriction, draw, reveal, own-assignment, and recovery APIs are implemented; address/privacy APIs remain | Phases 1-3 |
| 5. Database and persistence | **In Progress: Events/Participants/Invitations/Draws/Wishlists/Settings implemented** | Organizer/member indexes, conditional backfill, and DynamoDB invitation counters implemented. Live smoke verification passed in `ap-south-1` on 2026-12-20, including My Events role merging and invitation resolve/revocation/rate limits. Read-only backfill preview found zero event rows, zero participant rows, and zero missing indexes, so no writes were applied | Phase 4 contracts; remaining privacy/address persistence and production hardening |
| 6. Authentication, security, notifications | **In Progress** | Cognito verified `sub` scopes My Events and invitation ownership. Existing pool is configured for PASSWORD as the only first-auth factor, email-only verification and email-only recovery. React OIDC code + PKCE and FastAPI access-token verification are integrated; SMS routes are disabled. Live app E2E and security review remain. Consent/address and notifications remain unimplemented | Phases 4-5; Cognito configuration |
| 7. Frontend integration | **In Progress** | React/Vite My Events and invitation flows use authenticated API requests. Invitation metadata reloads from the backend; raw codes remain memory-only and creation is user-triggered. Frontend integration tests cover loading, explicit creation, and revocation. Remaining: browser end-to-end checks and polished auth states | Phase 4 contract; Phase 6 identity |
| 8. Testing and deployment | **In Progress** for unit/API tests and frontend build; **Not Started** for full live E2E, security review, and deployment | Backend tests and frontend build cover local integration; no cloud deployment, monitoring, or production hardening | Phases 4-7 |

## Phase 1 — Core matching engine — Completed

**Evidence:** `backend/app/matching/constraints.py`, `graph_builder.py`,
`matcher.py`, `validator.py`; hard-constraint tests in
`backend/tests/test_matching.py`.

**Implemented:** directed forbidden edges, exclusion of self edges, randomized
augmenting-path perfect matching, impossible matching errors, independent final
validation.

**Remaining:** add service-level validation once an API and persistence layer
exist. Existing engine tests are not API or database tests.

**Dependencies:** none.

## Phase 2 — Preference-aware matching — Completed

**Evidence:** `preference_scorer.py`, weighted branch in `matcher.py`, preference
tests in `test_matching.py`.

**Implemented:** receiver-to-preferred-giver mapping, one point for each
preferred giver-to-receiver edge, zero for ordinary eligible edges, Hungarian
maximum-weight matching, tie variation through shuffled input order, seeded
reproducibility tests.

**Limitations:** preferences have equal binary weight. Randomized row/column
order does not guarantee uniform sampling among optimal assignments. No
benchmark is present.

**Remaining:** revisit weighted priorities only if the product defines them.

**Dependencies:** Phase 1.

## Phase 3 — Dropout recovery — Completed

**Evidence:** `recovery.py` and `test_recovery.py`.

**Implemented:** before-draw filtering and draw; fresh rematch after an
unrevealed draw; after-reveal weighted recovery that maximizes preserved
eligible old giver assignments; independent validation; separate recovery
metadata including changed and affected IDs. Inputs are not mutated.

**Limitations:** functions do not persist versions, prevent access to old draws,
retain history, or send notifications. A trusted caller must enforce latest
version access and preserve historical revealed information.

**Remaining:** integrate these functions into a stateful service and test its
atomic version transition.

**Dependencies:** Phases 1–2.

## Phase 4 — Backend development — In Progress

**Evidence:** `backend/app/main.py` registers health, auth, event, membership,
invitation, participant, wishlist, preference, restriction, draw, reveal, and
assignment retrieval routes. Membership and invitation endpoints use verified
Cognito `sub`. Draw generation uses active participants and stored settings,
independently validates the assignment, and returns metadata only. Reveal
validates the latest draw and active roster before transitioning event state;
repeated reveal is idempotent. Assignment retrieval returns only the current
user's recipient. Withdrawal delegates to the pure recovery functions for
pre-reveal rematching and post-reveal minimum-change recovery. It preserves old
draw records, marks versions superseded, advances event state/version, excludes
withdrawn participants, and returns safe change and notification-candidate IDs.
Repeated post-draw requests replay stored metadata instead of making another
draw. Protected routes require Cognito access tokens and use verified `sub`
identity; health and Cognito managed sign-in entry points are outside the API.
Email-management routes are protected. Event, participant, invitation, draw, wishlist, and settings
repositories can use DynamoDB or their in-memory adapters. My Events merges
direct `USER#{sub}` membership and organizer indexes without a client identity
selector. Invitation endpoints enforce fixed-window subject limits.
`backend/API_DESIGN.md` documents the contract and remaining limitations.

**Remaining:** finish the live Cognito browser/API check and extend structured
error and integration coverage.

**Dependencies:** existing matching/recovery package; agreement on API design.

## Phase 5 - Database and persistence - In Progress: Events/Participants/Invitations/Draws/Wishlists/Settings implemented

**Evidence:** Event and Participant rows use `EVENT#{id}/META`,
`MEMBER#{participant_id}`, membership guard `USER#{sub}`,
My Events index `USER#{sub}/EVENT#{event_id}` plus organizer index
`USER#{sub}/OWNED#{event_id}`, and
`PARTICIPANT#{participant_id}/MEMBERSHIP`. Invitation lookup uses
`INVITE#{sha256_digest}/META` and event index `EVENT#{id}/INVITATION#{id}`.
Draw versions use
`EVENT#{id}/DRAW#{version:010d}`; assignment rows use
`EVENT#{id}/DRAW#{version:010d}#GIVER#{participant_id}`; recovery retry metadata
uses `EVENT#{id}/RECOVERY#{participant_id}`. Wishlists use
`EVENT#{id}/WISHLIST#{participant_id}`; preferences and restrictions use
`EVENT#{id}/SETTINGS#PREFERENCES#{participant_id}` and
`EVENT#{id}/SETTINGS#RESTRICTIONS#{participant_id}`. Wishlist reads resolve the
user membership guard and use direct keys. Settings event-prefix queries are
partition bounded. Private writes condition-check event-open and active-member
state. The draw adapter stages rows with
conditional writes, verifies the complete giver set/count, and publishes via
conditional transactions. Recovery atomically advances the event pointer and
count, withdraws the participant, promotes the new version, supersedes the old
one, and writes safe retry metadata. Moto tests and live AWS verification in
`ap-south-1` cover draw/recovery, wishlist/settings persistence, restart reads,
and history; the verification script removes only its unique temporary rows.

**Limitations:** the API is not deployed. Existing membership rows created
before the user event index was added need the conditional one-time backfill to
appear in My Events. The latest AWS preview found no event or participant rows
and no missing indexes; rerun the preview if legacy data is imported. The API
does not recover previously issued raw invitation codes; organizers can revoke
those invitations or explicitly create new ones. Editable wishlist/settings persistence is implemented. Draw versions
also snapshot matching inputs for recovery. Staging cleanup is explicit, not scheduled; the table has no TTL
configuration. The live verification script checks that wishlist, preference,
and restriction records can be read after repository reinitialization, then
removes its uniquely tagged event partitions and membership lookup rows.
Snapshots are subject to DynamoDB's 400 KB item limit and are
not yet split into child records. Recovery idempotency is participant-keyed
(one record per participant), not a general operation ID. Core-table access is
not production IAM hardened.

**Remaining:** verify with DynamoDB Local when Docker is available; add more
fault-injection and cross-process concurrency tests; define roster/snapshot
size limits and retention/cleanup policies; configure IAM/KMS, backups, alarms,
and deployment resources only in later AWS phases.

**Dependencies:** existing Event/Participant/Draw repository contracts and
matching/recovery services; other domains depend on their own persistence milestones.

## Phase 6 - Authentication, security, and notifications - In Progress

**Evidence:** The existing Cognito pool/client in `ap-south-1` is configured
for password-only first authentication, email-only verification, and email-only
password recovery. The owner verified actual Cognito email delivery and a login
redirect. Email and phone are still immutable username attributes; phone OTP
is off, but a phone identifier may remain usable with a password. The React
SPA uses OIDC authorization code + PKCE and keeps its
session in session storage. API requests send the Cognito access token; FastAPI
checks RS256 signature, issuer, expiry, token use, and app-client binding, then
uses the verified `sub`. `/api/v1/auth/me` provides a minimal identity check.
Backend SMS registration/login endpoints are disabled. Signup, email
verification, password login, and forgot-password remain on Cognito's managed
page; the SPA never handles a password or OTP. The requested OIDC scopes are
`openid email profile`, and the existing app client allows them.

**Remaining:** complete a live browser-to-API sign-in run with this code and
interactively verify signup, email confirmation, forgot-password, refresh, and
sign-out. Remove transitional optional `user_id` schema fields,
and complete security review. Phone is still an immutable Cognito username
attribute in the existing pool; it is no longer offered by the app's auth UI
or SMS routes. PII consent, address management, and notification delivery
remain unimplemented.

**Dependencies:** configured Cognito pool/client and allowed localhost callback;
future consent policy and notification design.

## Phase 7 - Frontend integration - In Progress

**Evidence:** React/Vite event pages exist. `/login` launches Cognito managed
login; authenticated API calls use access tokens and no longer send
client-selected `user_id` values.

**Remaining:** run a full live browser flow, recover memberships after local UI
cache loss, improve auth-loading/error states, and implement future
profile/contact consent flows.

**Dependencies:** Phase 4 API contracts, Phase 6 identity, and persistent
membership query support.

## Phase 8 - Testing and deployment - In Progress for unit/API tests and frontend build; live E2E/security/deployment pending

**Evidence:** backend unit/API/Moto suites exist. Authentication tests verify
signatures and claims with signed test JWTs; frontend tests cover the Cognito
hosted sign-in and logout redirects, and the production build checks
compilation. Live account registration, password recovery, and browser-to-API
checks still require an interactive Cognito email inbox flow.
There is no cloud deployment, monitoring, or production security review.

**Remaining:** sign in through the local SPA and confirm `/api/v1/auth/me`, test
token refresh/logout and protected event operations, add browser E2E coverage,
complete security review, and then plan deployment. Keep credentials and tokens
out of logs and screenshots.

**Dependencies:** Phases 4-7 and AWS deployment decisions.

## Immediate next priorities

1. Start DynamoDB Local when Docker is available and exercise Event, Participant, Draw, wishlist, settings, reveal, and recovery APIs with `STORAGE_BACKEND=dynamodb`.
2. Add cross-process race and fault-injection tests for staged writes, publication, recovery, and cleanup.
3. Complete the live SPA email/password sign-in, registration, email verification, forgot-password, logout, and `/api/v1/auth/me` checks.
4. Resolve the remaining profile and privacy decisions before adding those features; rerun the membership backfill preview if legacy event or participant records are imported.
5. Implement private profile/address storage and consent-aware retrieval in a separate milestone.

## Known technical limitations

- Protected business APIs require a Cognito access JWT and use verified `sub`.
  Cognito email/password configuration and managed login were verified; the full live app
  round trip still needs an end-to-end run. Optional legacy `user_id` fields are
  ignored by routes but remain in schemas.
- Old development records keyed by hand-entered IDs are not automatically
  linked to Cognito subjects. A secure migration/recreation plan is needed to
  use those records with authenticated accounts.
- Wishlist, current settings, Events, Participants, and Draws can use DynamoDB;
  the memory backend remains the default.
- DynamoDB draw/recovery publication is atomic for the current Core-table rows,
  but DynamoDB Local and multi-process fault injection have not been exercised.
,  The in-memory backend still has process-local coordination only.
