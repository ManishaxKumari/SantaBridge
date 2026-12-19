# Development Roadmap

This roadmap records repository evidence separately from future work. Statuses
refer to code currently present, not the original project vision.

| Phase | Status | Evidence / remaining work | Dependencies |
|---|---|---|---|
| 1. Core matching engine | **Completed** | `constraints.py`, `graph_builder.py`, augmenting-path matching and `validator.py`; tests in `test_matching.py` | None |
| 2. Preference-aware matching | **Completed** | `preference_scorer.py`, Hungarian weighted matching, seeded tests | Phase 1 |
| 3. Dropout recovery | **Completed** | Three pure flows, version/count/affected metadata, recovery tests | Phases 1–2 |
| 4. Backend development | **In Progress** | Health, event/participant, wishlist, preference/restriction, draw, reveal, own-assignment, and post-draw recovery APIs are implemented | Phases 1-3 |
| 5. Database and persistence | **In Progress: Events/Participants/Draws/Wishlists/Settings implemented** | DynamoDB adapters, staged draw publication, conditional private-data writes, Moto tests, and live AWS verification exist; DynamoDB Local and production hardening remain | Phase 4 contracts; validate DynamoDB Local |
| 6. Authentication, security, notifications | **In Progress: backend Cognito integration; AWS pool blocked** | Phone OTP registration/login, email verification endpoints, RS256 access-token validation, verified `sub` identity, protected API dependencies, and auth tests exist. No Cognito pool was created because an Organizations SCP denies SMS account/spend inspection; live OTP is unverified. Consent/address and notifications remain unimplemented | Phases 4-5; AWS SMS policy and route setup |
| 7. Frontend integration | **Not Started** | No frontend directory or UI code | Phase 4 contract; auth decisions |
| 8. Testing and deployment | **In Progress** for unit/API/Moto repository tests; **Not Started** for DynamoDB Local, E2E, security, and deployment | Matching, recovery, API, and DynamoDB repository tests exist; no cloud deployment, monitoring, or logs | Phases 4-7 |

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

**Evidence:** `backend/app/main.py` registers health, event, participant,
wishlist, preference, restriction, draw, reveal, and assignment retrieval
routes. Draw generation uses active participants and stored settings,
independently validates the assignment, and returns metadata only. Reveal
validates the latest draw and active roster before transitioning event state;
repeated reveal is idempotent. Assignment retrieval returns only the current
user's recipient. Withdrawal delegates to the pure recovery functions for
pre-reveal rematching and post-reveal minimum-change recovery. It preserves old
draw records, marks versions superseded, advances event state/version, excludes
withdrawn participants, and returns safe change and notification-candidate IDs.
Repeated post-draw requests replay stored metadata instead of making another
draw. Protected routes require Cognito access tokens and use verified `sub`
identity; health and phone-auth entry points are public. Email-management routes
are protected. Event, participant, draw, wishlist, and settings repositories
can use DynamoDB or their in-memory adapters.
`backend/API_DESIGN.md` documents the contract and remaining limitations.

**Remaining:** live Cognito setup is blocked by the AWS SMS SCP; extend
structured errors and integration tests.

**Dependencies:** existing matching/recovery package; agreement on API design.

## Phase 5 - Database and persistence - In Progress: Events/Participants/Draws/Wishlists/Settings implemented

**Evidence:** Event and Participant rows use `EVENT#{id}/META`,
`MEMBER#{participant_id}`, `USER#{user_id}`, and
`PARTICIPANT#{participant_id}/MEMBERSHIP`. Draw versions use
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

**Limitations:** the API is not deployed. Editable wishlist/settings persistence
is implemented, while authentication remains development-only. Draw versions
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

## Phase 6 - Authentication, security, and notifications - In Progress; live Cognito setup blocked

**Evidence:** Backend routes support phone registration/confirmation, SMS OTP
login, email add/verification, and RS256 Cognito access-token verification for
protected APIs. Services receive the verified Cognito `sub`; client-supplied
`user_id` values do not select identity. Tests cover Cognito adapter calls,
JWT signature/claims, missing bearer access, and a protected API using a signed
test token. AWS inspection found no pool in `ap-south-1`. The current assumed
role is explicitly denied `sms-voice:DescribeSpendLimits` and
`sms-voice:DescribeAccountAttributes` by an AWS Organizations SCP, so sandbox,
spend, and actual SMS delivery readiness cannot be established. No pool or
SMS resources were created.

**Remaining:** have the AWS Organizations administrator resolve the SMS SCP
restriction; inspect sandbox and budget/quota, configure a permitted SMS path
and any required India DLT route, provision an Essentials User Pool with
`SMS_OTP` and an `ALLOW_USER_AUTH` app client, then live-test registration,
login, email verification, and JWT validation. Remove the optional legacy
`user_id` fields after clients are migrated. Complete penetration/security
tests; implement PII encryption/key access and retention; add idempotent
participant-ID notifications without recipient names or assignment pairs.

**Dependencies:** AWS Organizations administrator for SMS access, Cognito
pool and SMS configuration, finalized API contracts, and later consent policy.

## Phase 7 — Frontend integration — Not Started

**Evidence:** no frontend directory or client code exists. React is a proposed
stack choice.

**Remaining:** implement event creation/joining, restriction and preference
forms, private wishlist editing, draw/reveal state, own assignment view, and
assignment update handling after recovery. Confirm UI framework and auth flow.

**Dependencies:** stable Phase 4 API, Phase 6 identity, persistence behavior.

## Phase 8 — Testing and deployment — In Progress for unit and API tests; Not Started for system testing and deployment

**Evidence:** matching and recovery tests plus health, event, participant,
wishlist, preference/restriction, draw, reveal, assignment, and withdrawal
recovery API tests exist.
Moto repository tests cover Event, Participant, Draw, reveal, and recovery
persistence, and the live AWS verification script covers a temporary repository
workflow. There is no full HTTP-to-AWS integration/E2E/security suite,
deployment template, monitoring, or cloud deployment. Use the current test run
result rather than older recorded counts.

**Remaining:** add service and API integration tests, E2E workflows, security and
privacy tests, concurrent draw tests, then decide and configure AWS deployment.
Add operational logging and monitoring with sensitive data redacted.

**Dependencies:** API, persistence, auth, frontend; AWS decisions.

## Immediate next priorities

1. Start DynamoDB Local when Docker is available and exercise Event, Participant, Draw, wishlist, settings, reveal, and recovery APIs with `STORAGE_BACKEND=dynamodb`.
2. Add cross-process race and fault-injection tests for staged writes, publication, recovery, and cleanup.
3. Resolve the AWS SMS SCP restriction and complete live Cognito phone OTP verification before enabling shared use.
4. Resolve the product decisions in [DATABASE_DESIGN.md](../DATABASE_DESIGN.md) before adding invitations, profile data, or privacy settings.
5. Implement private profile/address storage and consent-aware retrieval in a separate milestone.

## Known technical limitations

- Protected business APIs now require a Cognito access JWT and use verified
  `sub`. The verifier and auth flows have only local test coverage because no
  AWS User Pool is configured. Optional legacy `user_id` fields are ignored by
  routes but remain in transition schemas.
- Wishlist, current settings, Events, Participants, and Draws can use DynamoDB.
  The memory backend remains the default.
- DynamoDB draw/recovery publication is atomic for the current Core-table rows,
  but DynamoDB Local and multi-process fault injection have not been exercised.
  The in-memory backend still has process-local coordination only.
- The JWT verifier and auth flows have mock/local test coverage only; the AWS
  pool is not provisioned, so phone OTP, email verification, and live token
  issuer/JWKS behavior are not verified.
- Optional legacy `user_id` fields remain in request schemas for transition
  compatibility, but protected routes overwrite them with verified `sub`.
- Full assignment maps are returned to the trusted caller of the pure matcher
  and recovery functions; API/service boundaries must prevent broad disclosure.
- Recovery metadata is participant-keyed and supports one idempotent response
  per withdrawn participant, not a general operation history.
- Preference weights are equal and binary, and tie shuffling is not uniform
  sampling over optimal draws.
- User profile, addresses, invitations, phone sharing, delivery-address consent, and private delivery-address retrieval are design-only; no related code exists.
- No performance benchmarks, database integration tests, security tests, or deployment evidence exist.

## Open design decisions and future enhancements

Open questions about event lifecycle, invitations, organizer removal, wishlist
visibility, history retention, and notification behavior are listed in
[API_DESIGN.md](../backend/API_DESIGN.md). Possible later enhancements include
anonymous messaging, gift delivery tracking, recommendations, and multiple
event management; these are not current implementation commitments.
