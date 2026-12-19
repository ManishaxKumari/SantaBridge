# Development Roadmap

This roadmap records repository evidence separately from future work. Statuses
refer to code currently present, not the original project vision.

| Phase | Status | Evidence / remaining work | Dependencies |
|---|---|---|---|
| 1. Core matching engine | **Completed** | `constraints.py`, `graph_builder.py`, augmenting-path matching and `validator.py`; tests in `test_matching.py` | None |
| 2. Preference-aware matching | **Completed** | `preference_scorer.py`, Hungarian weighted matching, seeded tests | Phase 1 |
| 3. Dropout recovery | **Completed** | Three pure flows, version/count/affected metadata, recovery tests | Phases 1–2 |
| 4. Backend development | **In Progress** | Health, event/participant, wishlist, preference/restriction, draw, reveal, own-assignment, and post-draw recovery APIs are implemented | Phases 1-3 |
| 5. Database and persistence | **In Progress (temporary repositories only)** | Event, participant, wishlist, settings, and draw repositories are process-local memory; no durable persistence or finalized schema | Phase 4 service access patterns |
| 6. Authentication, security, notifications | **Not Started** | API design documents Cognito and privacy rules; no auth or delivery code | Phases 4–5; resolve access policies |
| 7. Frontend integration | **Not Started** | No frontend directory or UI code | Phase 4 contract; auth decisions |
| 8. Testing and deployment | **In Progress** for matching and API tests; **Not Started** for system testing/deployment | Matching, recovery, and API tests exist; no E2E, security, cloud deployment, monitoring, or logs | Phases 4-7 |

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
draw. All routes use development identity and in-memory repositories.
`backend/API_DESIGN.md` documents the contract and remaining limitations.

**Remaining:** derive identity from verified authentication; replace in-memory
state with durable atomic persistence; extend structured errors and integration
tests.

**Dependencies:** existing matching/recovery package; agreement on API design.

## Phase 5 - Database and persistence - In Progress (temporary in-memory repositories)

**Evidence:** process-local `InMemoryEventRepository`,
`InMemoryParticipantRepository`, `InMemoryWishlistRepository`,
`InMemorySettingsRepository`, and `InMemoryDrawRepository` exist. There is
no durable database client, migration, or finalized schema. Data disappears
when the server process stops; other entities remain proposed only.

**Remaining:** replace temporary event storage with local/durable persistence and choose the final database; define access
patterns and keys; persist events, membership, private inputs, versioned draws,
assignments, and audit data; make draw and recovery writes atomic; handle
concurrent updates and failed writes.

**Dependencies:** Phase 4 service boundaries and agreed data access patterns.

## Phase 6 — Authentication, security, and notifications — Not Started

**Evidence:** Cognito and privacy policy are proposed in `API_DESIGN.md`; there
is no auth integration, authorization middleware, queue, or notification code.

**Remaining:** establish identity-to-participant mapping; enforce own-assignment
authorization and organizer boundaries; protect private data and secrets; add
idempotent notification delivery addressed by participant ID. Messages must
not include recipient names.

**Dependencies:** API and persistence; notification delivery decision.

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
The repository has no integration/E2E/security suite, deployment
templates, monitoring, or cloud configuration. Run the complete suite after
changes and use its current result rather than older recorded counts.

**Remaining:** add service and API integration tests, E2E workflows, security and
privacy tests, concurrent draw tests, then decide and configure AWS deployment.
Add operational logging and monitoring with sensitive data redacted.

**Dependencies:** API, persistence, auth, frontend; AWS decisions.

## Immediate next priorities

1. Resolve the assumptions at the end of [API_DESIGN.md](../backend/API_DESIGN.md).
2. Choose the smallest local persistence approach that supports event state,
   draw versions, and atomic updates.
3. Build service operations and route tests before integrating cloud services.
4. Preserve privacy in every response model, especially assignment and recovery
   responses.

## Known technical limitations

- Business APIs use client-supplied `user_id` only as temporary development
  identity. It is forgeable and does not provide production authorization.
- All API repositories are process-local in-memory stores; state disappears on
  restart and there are no persistence transactions or multi-worker guarantees.
- Post-draw withdrawal/recovery is exposed, but persistence is process-local
  and does not provide a durable cross-repository transaction.
- The development `user_id` on assignment retrieval is forgeable. The endpoint
  has no arbitrary participant selector, but verified authentication is needed
  to ensure a caller cannot claim another participant's identity.
- Draw storage uses process-local repositories and in-process locks/rollback.
  It has no durable transaction or multi-worker atomicity guarantee.
- Full assignment maps are returned to the trusted caller of the pure matcher
  and recovery functions; API/service boundaries must prevent broad disclosure.
- Recovery metadata is descriptive. The current in-memory draw service also
  enforces latest-version retrieval within one process, but this is not durable
  or safe across multiple workers.
- Preference weights are equal and binary, and tie shuffling is not uniform
  sampling over optimal draws.
- No performance benchmarks, integration tests, security tests, or deployment
  evidence exist.

## Open design decisions and future enhancements

Open questions about event lifecycle, invitations, organizer removal, wishlist
visibility, history retention, and notification behavior are listed in
[API_DESIGN.md](../backend/API_DESIGN.md). Possible later enhancements include
anonymous messaging, gift delivery tracking, recommendations, and multiple
event management; these are not current implementation commitments.
