# Development Roadmap

This roadmap records repository evidence separately from future work. Statuses
refer to code currently present, not the original project vision.

| Phase | Status | Evidence / remaining work | Dependencies |
|---|---|---|---|
| 1. Core matching engine | **Completed** | `constraints.py`, `graph_builder.py`, augmenting-path matching and `validator.py`; tests in `test_matching.py` | None |
| 2. Preference-aware matching | **Completed** | `preference_scorer.py`, Hungarian weighted matching, seeded tests | Phase 1 |
| 3. Dropout recovery | **Completed** | Three pure flows, version/count/affected metadata, recovery tests | Phases 1–2 |
| 4. Backend development | **In Progress** | Health, event/membership, invitations, wishlist/settings, draw/reveal/recovery, profile, addresses, privacy, member-contact, and delivery-address APIs implemented. Remaining: browser live E2E and production IAM/error review | Phases 1-3 |
| 5. Database and persistence | **In Progress** | Core and Private tables both provisioned in `ap-south-1`; profile/address/privacy adapters use SantaBridgePrivate and uniquely tagged live smoke verification passed. In-memory adapters remain. IAM least privilege, audit history, retention, backups, and deployment are pending | Phase 4 contracts; AWS credentials and table access |
| 6. Authentication and security | **In Progress** | Custom email/password SRP, email verification and reset screens use existing Cognito pool; OAuth authorization-code + PKCE and FastAPI JWT validation are integrated. Live browser-to-API run, IAM review, and consent audit are pending | Phases 4-5; Cognito configuration |
| 7. Frontend integration | **In Progress** | React screens cover auth, mandatory name/mobile onboarding, saved addresses, event-specific consent, member contact, current-giver delivery address, and flexible wishlist entry (title-only, optional details/prices, specific Amazon.in link, budget-filtered search). Live browser E2E and visual QA across devices remain. Amazon catalog selection awaits eligible Creators API access | Phase 4 contracts; Phase 6 identity |
| 8. Testing and deployment | **In Progress** | Lambda/Mangum, API Gateway HTTP API, scoped IAM, EventBridge deadline milestone handler, Amplify monorepo build and SPA routing are prepared. Local tests/build pass; live browser E2E, security review and deployment remain pending | Phases 4-7 and explicit deployment approval |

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

Profile onboarding, owner-only address CRUD, event-specific privacy consent,
member phone contact, and current-giver delivery-address routes are also
implemented. Profile routes bind verified email from the signed Cognito ID token
to the access-token `sub`; no client identity selector is used.

**Remaining:** finish a live Cognito browser/API check and complete IAM and
security review.

**Dependencies:** existing matching/recovery package; agreement on API design.

## Phase 5 - Database and persistence - In Progress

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
state. Private data uses `SantaBridgePrivate` items `USER#{sub}/PROFILE`,
`USER#{sub}/ADDRESS#{address_id}`, and
`USER#{sub}/EVENT#{event_id}#PRIVACY`. Conditional writes protect updates;
address edits increment a version and consent pins that version so old consent
cannot silently expose a changed address. The table is live in `ap-south-1`,
on-demand, with AWS-managed DynamoDB encryption. The draw adapter stages rows with
conditional writes, verifies the complete giver set/count, and publishes via
conditional transactions. Recovery atomically advances the event pointer and
count, withdraws the participant, promotes the new version, supersedes the old
one, and writes safe retry metadata. Moto tests cover local private repository
operations. Live AWS verification covers the private table schema, profile and
address persistence after repository recreation, consent, and transactionally
authorized current-giver access; its script removes only uniquely tagged rows.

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
SPA retains OIDC authorization code + PKCE and session storage. Branded
email/password screens use the Cognito SRP SDK for password sign-in, email
confirmation, and password recovery. API requests send the Cognito access token; FastAPI
checks RS256 signature, issuer, expiry, token use, and app-client binding, then
uses the verified `sub`. `/api/v1/auth/me` provides a minimal identity check.
Backend SMS registration/login endpoints are disabled. Passwords go from the
SPA to Cognito over TLS using SRP and never go to the SantaBridge API. The requested OIDC scopes are
`openid email profile`, and the existing app client allows them.

**Remaining:** complete a live browser-to-API run for signup, email
confirmation, password reset, token refresh, sign-out and protected APIs.
Remove transitional optional `user_id` schema fields and complete security
review. Phone remains a Cognito username attribute in the pool but is not used
by the custom auth UI; app profile phone is separate unverified data. Consent
audit history and notification delivery remain unimplemented.

**Dependencies:** configured Cognito pool/client and allowed localhost callback;
future consent policy and notification design.

## Phase 7 - Frontend integration - In Progress

**Evidence:** React/Vite has branded Create Account, Sign In, Email Verification,
and Forgot Password forms. It also has mandatory name/mobile onboarding,
saved-address CRUD, event privacy choices, member phone view, and current
recipient address display. Forms call Cognito or FastAPI; they do not use demo
records. OAuth PKCE remains available.

**Remaining:** manually exercise the full journey against live Cognito and
DynamoDB, and do responsive/accessibility QA with users.

**Dependencies:** Phase 4 API contracts, Phase 6 identity, and persistent
membership query support.

## Phase 8 - Testing and deployment - In Progress for unit/API tests and frontend build; live E2E/security/deployment pending

**Evidence:** backend full suite: 184 tests passed. Frontend suite: 20 tests
passed. Production Vite build succeeded and reports a large 3D landing-page
chunk. Cognito/JWT and private repository tests include local or mocked paths;
live AWS private-data smoke verification is separate. Live browser registration
and password reset still need interactive mailbox testing. Deployment scripts,
SAM template, and Amplify instructions are prepared but have not been deployed.
There is no cloud deployment, monitoring, or production security review. The
SAM and Amplify deployment preparation is documented in
[DEPLOYMENT.md](DEPLOYMENT.md); it has not been deployed.

**Remaining:** sign in through the local SPA and confirm `/api/v1/auth/me`, test
token refresh/logout and protected event operations, add browser E2E coverage,
complete security review, and then plan deployment. Keep credentials and tokens
out of logs and screenshots.

**Dependencies:** Phases 4-7 and AWS deployment decisions.

## Immediate next priorities

1. Complete interactive Cognito signup, email verification, password reset, login, logout, and profile-onboarding browser checks.
2. Complete interactive Cognito browser checks for signup, verification, password recovery, login, logout, and profile onboarding.
3. Add multi-process and fault-injection tests for address/privacy races and draw recovery.
4. Define PII retention/deletion and consent-audit policies; implement audit history if required.
5. Review the generated SAM change set, approve deployment, then verify API Gateway/Lambda, deadline schedules, Cognito redirects, Amplify routing, alarms, backup posture, and production CORS before real-user onboarding.

## Known technical limitations

- Protected business APIs require a Cognito access JWT and use verified `sub`.
  Cognito email/password configuration and managed login were verified; the full live app
  round trip still needs an end-to-end run. Optional legacy `user_id` fields are
  ignored by routes but remain in schemas.
- Old development records keyed by hand-entered IDs are not automatically
  linked to Cognito subjects. A secure migration/recreation plan is needed to
  use those records with authenticated accounts.
- Profiles, addresses and current event privacy settings can use
  SantaBridgePrivate; events, members, draws and participant inputs can use
  SantaBridgeCore. The memory backend remains the default.
- Private data uses the table's AWS-managed encryption at rest, but scoped IAM
  roles, append-only consent audit, and account deletion/retention are pending.
- DynamoDB draw/recovery publication is atomic for the current Core-table rows,
  but DynamoDB Local and multi-process fault injection have not been exercised.
,  The in-memory backend still has process-local coordination only.
