# System Architecture

This document distinguishes the **implemented backend** from the **proposed
complete gifting platform**. Events, Participants, draws, assignments, reveal
state, recovery idempotency records, wishlists, and settings can use DynamoDB
repositories. All domains retain in-memory adapters for tests/local development.
DynamoDB Local setup is documented, and the Core table is provisioned in AWS
`ap-south-1`; the API itself is not deployed. A Cognito User Pool and app client
are manually configured in `ap-south-1`; the pool is configured for password
first factor, email-only verification, and email-only recovery. The React SPA
uses branded email/password SRP screens and retains the hosted OIDC
authorization-code + PKCE path. FastAPI verifies access JWTs; profile routes
also verify the signed ID token for trusted email. Profile, saved addresses,
event consent, and controlled contact/address APIs are implemented. The
`SantaBridgePrivate` table is provisioned in `ap-south-1` and its repository
path has live smoke coverage. A live browser-to-API run remains pending. Lambda,
API Gateway, Lambda, EventBridge Scheduler, and Amplify hosting are prepared in
the repository but are not deployed.

See [Database Design](../DATABASE_DESIGN.md) for the proposed DynamoDB schema,
access patterns, authorization details, transaction plan, and migration path;
see [API Design](../backend/API_DESIGN.md) for current and proposed API
contracts.

## 1. Current and proposed architecture

```mermaid
flowchart TB
  subgraph Implemented[Implemented local application]
    Client[React SPA or Swagger/HTTP client]
    FastAPI[FastAPI app]
    Routes[Health, Cognito auth, event, membership, invitation, participant, wishlist, settings, draw, assignment, profile, address, privacy routes]
    Services[Event, membership, invitation, participant, wishlist, settings, draw, withdrawal, private-data services]
    Repositories[In-memory or DynamoDB repository adapters]
    DB[(SantaBridgeCore or DynamoDB Local)]
    PrivateDB[(SantaBridgePrivate in ap-south-1)]
    Match[Pure Python matching and recovery package]
    Tests[Pytest unit and API tests]
    CurrentCognito[Existing Cognito User Pool / managed login]
    Client -->|OIDC code + PKCE| CurrentCognito
    Client -->|Bearer access JWT| FastAPI --> Routes --> Services
    Services --> Repositories
    Repositories --> DB
    Repositories --> PrivateDB
    Services --> Match
    Tests --> Services
    Tests --> Match
  end

  subgraph Proposed[Proposed AWS platform; not deployed]
    Web[Amplify-hosted client]
    Cognito[Amazon Cognito]
    Gateway[API Gateway]
    Lambda[AWS Lambda / FastAPI adapter]
    Core[(DynamoDB SantaBridgeCore)]
    Private[(DynamoDB SantaBridgePrivate + KMS)]
    Streams[DynamoDB Streams]
    EB[Amazon EventBridge]
    Notify[Notification worker]
    Web -->|HTTPS| Gateway --> Lambda
    Cognito -->|Verified JWT subject| Gateway
    Lambda --> Core
    Lambda --> Private
    Core --> Streams --> EB --> Notify
  end
```

The AWS flow is a target architecture, not a deployment claim. EventBridge
notification work uses a durable outbox record and stream consumer; DynamoDB
and EventBridge do not share an atomic transaction.

## 2. Implemented component responsibilities

| Component | Status | Responsibility and boundary |
|---|---|---|
| FastAPI application | Implemented | Registers health plus versioned business routers. Swagger is available at `/docs` locally. |
| API routes | Implemented | Parse HTTP input, call services, serialize schemas, map errors. They do not generate assignments themselves. |
| Services | Implemented | Event, membership, invitation, participant, wishlist, settings, draw/reveal/assignment, and withdrawal orchestration. Cognito `sub` is the API identity; legacy `user_id` fields still present on older schemas are ignored for identity. |
| In-memory repositories | Implemented | Events, participants, wishlists, settings, and draws have memory adapters for tests/local use. |
| DynamoDB Event/Participant repositories | Implemented; selectable | Persist event and membership records in the configured Core table; conditional transactions protect duplicate joins and participant count/status changes and increment a roster revision used to reject stale draw publication. |
| DynamoDB Draw repository | Implemented; selectable with `STORAGE_BACKEND=dynamodb` | Persists staged/versioned draws, per-giver assignment rows, reveal/superseded state, and withdrawal recovery metadata in the Core table. Staging and atomic pointer publication prevent partial versions from becoming current. |
| DynamoDB Wishlist/Settings repositories | Implemented; selectable | Wishlists, preferences, and restrictions persist in Core-table event partitions. Wishlist read resolves membership by `user_id`; settings keys are participant- and event-scoped. Wishlist items may contain only a required title, with optional details, user-estimated price, preferred maximum, and an Amazon.in product URL. Writes condition-check event-open and active-member state. |
| DynamoDB Invitation repository | Implemented; selectable | Stores only a SHA-256 digest, expiration and revocation metadata in `SantaBridgeCore`; organizer event index supports revocation without scans. |
| User event indexes | Implemented for new records | Membership writes `USER#{CognitoSub}` / `EVENT#{eventId}` transactionally; event creation writes `USER#{CognitoSub}` / `OWNED#{eventId}` transactionally. My Events merges them with direct partition queries. Legacy rows are backfilled conditionally by the maintenance script. |
| Invitation rate limit | Implemented | DynamoDB stores one fixed-window counter per hashed Cognito subject/action. Create: 5/hour; resolve: 30/minute; join: 10/minute; revoke: 10/hour. Responses use `429` and `Retry-After`; API Gateway has an additional stage throttle. |
| Private profile/address/privacy repository | Implemented; selectable | `USER#{sub}/PROFILE`, `USER#{sub}/ADDRESS#{id}`, and `USER#{sub}/EVENT#{event_id}#PRIVACY` rows live in SantaBridgePrivate. An in-memory adapter remains for tests. |
| Matching package | Implemented | Framework- and storage-independent hard constraints, candidate graph, preference scoring, matching, independent validation, and pure recovery. |
| Cognito API and JWT verifier | Integrated; live app E2E pending | Existing pool/client is configured for password first factor, email verification and recovery. SPA OIDC code + PKCE client and FastAPI RS256 access-token verifier are implemented. SMS routes are disabled. Automated tests cover signed test JWTs; live SPA flow still needs end-to-end verification. |
| User/contact profile and saved addresses | Implemented; live persistence verified | Mandatory full name/mobile onboarding, optional saved addresses, owner-only CRUD. Mobile is unverified; verified email comes from the Cognito ID token. |
| Event privacy and address consent | Implemented; live repository verification complete | Independent phone/address consent defaults false. Consented phone is visible only to active event members; address is visible only to the current giver after reveal while consent/address version and membership remain valid. No organizer bypass. |
| AWS deployment | Prepared, not deployed | `template.yaml` defines Lambda, API Gateway HTTP API, scoped IAM, EventBridge Scheduler, and log groups. Existing Core/Private tables and Cognito are parameters; the template creates no database or identity resources. Amplify build and SPA rewrite instructions are ready. |
| Notifications | Not implemented | Recovery returns participant ID candidates only; no messages are sent. |

### Current routes and services

Current API capabilities include event creation/retrieval and My Events; expiring,
revocable invitations; participant join/roster/withdrawal; private wishlist,
preferences and restrictions; draw/reveal/own-assignment; profile onboarding,
saved addresses, event consent, consented member contact, and current-giver
delivery-address retrieval. Exact contracts are in
[API Design](../backend/API_DESIGN.md).

## 3. Current matching architecture

| Module | Responsibility |
|---|---|
| `constraints.py` | Validate participant IDs and directed forbidden pairs; define `MatchingError`. |
| `graph_builder.py` | Build permissible giver-to-recipient edges, removing self edges and forbidden pairs. |
| `preference_scorer.py` | Convert `receiver_id -> preferred giver IDs` to positive `(giver, receiver)` edge scores. |
| `matcher.py` | Use augmenting-path maximum matching without scores and Hungarian maximum-weight assignment when preferences/other weights apply. |
| `validator.py` | Independently validate complete one-to-one assignments and hard restrictions. |
| `recovery.py` | Pure before-draw, pre-reveal, and post-reveal recovery algorithms and metadata. |

With no weights, augmenting-path search is O(VE) worst case for this
implementation. The weighted Hungarian path is O(n^3) time and O(n^2) space.
Soft preferences are binary and equal-weight. Revealed recovery scores each
still-valid previous assignment above soft preference edges so the objective is
to preserve the greatest number of old assignments first, then use preferences
as a tie-break. The matcher does not promise uniform sampling among optimal
draws. These algorithms are already implemented and should remain independent
of DynamoDB, HTTP, and AWS SDKs.

## 4. Proposed application layers

```mermaid
flowchart LR
  UI[Client UI] -->|HTTPS + Cognito JWT| Route[API Gateway / route adapter]
  Route --> Schema[Pydantic validation]
  Schema --> Service[Application service]
  Service --> AuthZ[Identity + event authorization]
  Service --> Domain[Existing matching package]
  Service --> Repo[Repository protocols]
  Repo --> Core[(Core DynamoDB table)]
  Repo --> Vault[(Private PII table)]
```

- **Frontend:** sends user inputs and displays authorized responses. It never
  generates a draw or decides which addresses are accessible.
- **API Gateway / route layer:** validates JWT at the edge where configured,
  applies throttling/WAF as appropriate, parses request schemas, and returns
  structured responses. FastAPI can remain the application interface through a
  Lambda adapter or be replaced only after an explicit architecture decision.
- **Identity adapter:** verifies Cognito JWT issuer, audience/client, signature,
  expiry, and claims, then maps `sub` to an internal user ID. Services never
  trust a body/query `user_id` in production.
- **Service layer:** authorizes event membership, organizer actions, deadlines,
  privacy consent, and expected versions; orchestrates repository operations;
  calls the existing matching functions; independently validates assignments.
- **Matching layer:** receives IDs and directed constraints, returns a mapping
  only to trusted service code. It has no user/contact/address fields.
- **Repository layer:** protocols define domain-oriented operations. In-memory
  adapters remain useful for unit tests; DynamoDB adapters own key expressions,
  conditional writes, transactions, pagination, and serialization.
- **Persistence:** Core stores event/workflow items; Private stores contact and
  saved-address data behind narrower IAM/KMS permissions. See database design.
- **Notification worker:** consumes committed outbox records through Streams
  and EventBridge, and sends generic assignment-update notices addressed by
  participant ID. It must not include recipient names or assignment pairs.

## 5. Proposed logical data model

This conceptual model spans implemented and planned records. User profiles,
saved addresses, and current privacy consent now use SantaBridgePrivate;
notification outbox, append-only consent history, and audit entities remain
planned.

```mermaid
erDiagram
  USER ||--o{ USER_ADDRESS : owns
  USER ||--o{ PARTICIPANT : joins
  USER ||--o{ EVENT : organizes
  EVENT ||--o{ INVITATION : issues
  EVENT ||--o{ PARTICIPANT : includes
  PARTICIPANT ||--|| EVENT_PRIVACY : configures
  PARTICIPANT ||--o| WISHLIST : submits
  PARTICIPANT ||--|| SETTINGS : configures
  EVENT ||--o{ DRAW : versions
  DRAW ||--|{ ASSIGNMENT : contains
  PARTICIPANT ||--o{ ASSIGNMENT : giver
  PARTICIPANT ||--o{ ASSIGNMENT : recipient
  PARTICIPANT ||--o{ ADDRESS_CONSENT : grants
  EVENT ||--o{ RECOVERY_HISTORY : records
  EVENT ||--o{ AUDIT_LOG : records
  EVENT ||--o{ NOTIFICATION_RECORD : schedules
```

The recommended physical layout is two DynamoDB tables:

- **SantaBridgeCore:** events, invitations (digest only), membership, wishlists,
  settings, draw metadata, assignment rows, and recovery history. Append-only
  consent history, audit events, and notification outbox records are planned.
- **SantaBridgePrivate:** profiles, unverified mobile contact, saved addresses,
  and current per-event privacy consent. It uses AWS-managed DynamoDB encryption;
  narrower IAM roles and a customer-managed KMS key remain planned.

The full item key design and access-pattern matrix are in
[DATABASE_DESIGN.md](../DATABASE_DESIGN.md). Physical tables do not map one to
one to the logical entities.

## 6. Privacy and authorization architecture

### Identity mapping

The branded SPA uses Cognito SRP for email/password sign-in and Cognito APIs for
email confirmation and password recovery. It retains OIDC authorization code +
PKCE and the managed login fallback. Both paths store tokens in browser session
storage and send the access token to FastAPI. Profile routes also send the ID
token in a separate header so FastAPI can verify the email claim. The API
validates the signature using the user pool JWKS plus issuer, expiry, token-use,
and client binding, and passes the verified `sub` to services. The existing
pool's first-auth factor is `PASSWORD`; email is the only auto-verified
attribute and verified email is the only recovery channel. SMS routes are
disabled. The application has not yet been exercised end-to-end through a live
browser token and protected API call.
There is no separate internal Users table; legacy body `user_id` values are
ignored as identity inputs. The existing pool still has both `email` and
`phone_number` in immutable `UsernameAttributes`; password is the only first
factor, so phone OTP is disabled but the pool may still accept phone as a
password-login identifier. Email-only sign-in identifiers would require a new
pool and a user migration.

### Phone-number visibility

Phone sharing is a per-event consent separate from address consent. It defaults
off and can be enabled only by the active participant who owns the phone.
Mobile numbers are unverified and the authorized contact response says so.
General roster responses never contain phone numbers. The service checks caller
and target active membership in the same event and target event consent.
Organizer status grants no bypass; an organizer who is also an active member is
subject to the same check.

### Delivery-address visibility

Address sharing is a separate event consent, defaults off, and references a
user-owned saved address. Only after reveal may the current active assigned
giver retrieve it. The service rechecks the event's latest version, assignment,
recipient membership, consent, and address ownership. It does not return the
recipient's phone/email. Revocation blocks subsequent reads. Recovery changes
the authorized giver because the service resolves against the new current
assignment; an old giver loses access and a new giver gains access only while
consent is still enabled. Previously copied address information cannot be
recalled.

### Assignment and organizer privacy

Draw creation/reveal APIs return metadata only. Assignment retrieval has no
participant selector and resolves only the caller's own giver row. Organizers
administer the event but do not automatically receive assignments, private
preferences, wishlists, phone numbers, or addresses. Normal read APIs expose the
latest committed version only; historical records are never served through
ordinary assignment routes.

## 7. Draw/recovery publication and concurrency

The in-memory service uses process-local locks and rollback. This cannot
coordinate multiple workers. In DynamoDB mode, the draw repository stages
immutable assignment rows under a non-published version and verifies the full
giver set before publishing. A conditional transaction atomically switches
`EVENT/META`, marks the draw published, and, during recovery, withdraws the
participant, updates the active count, supersedes the old version, and writes
safe recovery metadata. It writes no audit/outbox row yet. Readers use the
current pointer; own-assignment retrieval reads the caller's one giver row after
checking current event/draw state and membership. A failed stage cannot replace
the previous pointer. Assignment rows are written outside a transaction, so the
approach supports more than 100 participants without violating DynamoDB's
transaction action cap. The exact strategy and limits are detailed in
[DATABASE_DESIGN.md](../DATABASE_DESIGN.md).

Expected-version and participant-roster revision conditions prevent stale
draws, duplicate reveals, and competing recovery commits across processes.
Caught stage failures get best-effort cleanup; process termination can leave an
unpublished row for the explicit post-expiry cleanup operation. Repeated recovery uses a durable
participant-keyed record to replay the safe response. Staging records are marked
failed on write errors and can be explicitly cleaned after their 24-hour expiry;
cleanup is not scheduled, and stale rows are harmless because staging is never
read as published. Consent revisions, general audit history, and notification
outbox writes are not implemented. The application should not use a distributed
lock when conditional state changes are sufficient.

## 8. User-data and gifting flow

```mermaid
sequenceDiagram
  participant U as User
  participant UI as Client
  participant C as Cognito
  participant API as API / service
  participant Core as Core table
  participant Vault as Private table
  participant M as Matching package
  U->>C: Sign in using managed email/password page
  C-->>UI: Authorization code after OIDC flow
  UI->>C: Exchange code with PKCE verifier
  C-->>UI: Access token and session
  UI->>API: Create event or join with bearer access token
  API->>Core: Store event membership and privacy defaults
  U->>API: Set independent phone/address consent, wishlist, restrictions
  API->>Core: Store event-scoped inputs and address ID consent
  UI->>API: Save a personal address
  API->>Vault: Store encrypted user-owned address
  API->>Core: Load active roster and settings for draw
  API->>M: IDs + constraints + preferences
  M-->>API: Valid full matching (service-only)
  API->>Core: Stage assignment rows, then conditionally publish version
  U->>API: Reveal / get own assignment / request authorized address
  API->>Core: Verify latest draw, membership, consent
  API->>Vault: Read only the selected address after authorization
  API-->>UI: Own recipient and explicitly consented delivery address only
```

The phone visibility endpoint and delivery endpoint are separate from the
general roster and own-assignment responses. Address details are fetched only
after all authorization checks and are not copied into event or assignment
records.

## 9. AWS target mapping

| AWS service | Proposed responsibility | Current status |
|---|---|---|
| Amazon Cognito | Managed login, password authentication, email verification/recovery, OIDC tokens, JWT identity | Pool/client configured in `ap-south-1`; SPA integration and backend verifier implemented; full live app E2E pending |
| API Gateway | HTTPS routing, throttling, JWT authorizer, request size limits | Not configured |
| AWS Lambda | Run API/service code and background consumers | Not configured |
| DynamoDB | Core workflow table, conditional writes, future Streams | Core table provisioned in `ap-south-1`; Event/Participant/Draw adapters and live verification implemented. Private-data table and Streams not configured |
| AWS KMS / IAM | Encryption and least-privilege access to PII and invitation HMAC secrets | Not configured |
| Amazon EventBridge Scheduler | Record join/wishlist deadline milestones for newly created events | Handler and scheduler wiring implemented in source/SAM; not deployed. APIs still enforce deadlines synchronously. No notification or automatic draw is triggered. |
| AWS Amplify | Host the React web client | Monorepo build file and SPA rewrite are prepared; hosting app not created |

## 10. Error handling, validation, and observability

Pydantic validates request shape; services validate state, membership, consent,
and ownership; the matching validator checks every generated assignment
independently. Database conditional failures become safe `409` conflicts,
missing resources become non-enumerating `404` where appropriate, and
impossible matching remains a structured client error without returning partial
assignments. Do not leak whether a phone, address, invitation, or user record
exists when the caller is not authorized.

Use request/correlation IDs and audit actor/action/outcome, not secrets or
payloads. Redact JWTs, invitation codes, OTPs, phone/address data, wishlist
content, and assignment mappings from logs, traces, and error reporting. Alert
on repeated invitation guessing, consent-denied access attempts, transaction
conflicts, and failed outbox delivery without logging sensitive values.

## 11. Migration sequence

1. Approve access patterns, invitation policy, size limits, consent lifecycle,
   and retention decisions in [DATABASE_DESIGN.md](../DATABASE_DESIGN.md).
2. Extend repository protocols and unit-tested in-memory adapters for profile,
   address, invitation, and privacy consent without putting boto3 in services.
3. Implement and test DynamoDB repositories, IAM/KMS policies, TTL cleanup,
   conditional writes, staging, and pointer commits in an isolated AWS account.
4. Verify the app client is public (no secret), complete live SPA email/password registration and sign-in, verify email, test forgot-password and logout, then call `/api/v1/auth/me` with the resulting access token.
   Remove transitional `user_id` request fields after clients are migrated.
5. Add new sensitive APIs only after service authorization and repository
   consistency tests exist.
6. Deploy with alarms, backups, Streams/outbox recovery, and audit retention;
   run privacy, concurrency, and end-to-end tests before user data is onboarded.

The Core table is durable, so legacy event and participant records may need
index backfill. The live smoke test passed in `ap-south-1` on 2026-12-20. Its
read-only backfill preview found no event or participant rows and no missing
indexes, so no write-mode migration was needed. Re-run the preview before
applying if legacy records are introduced. Keep in-memory adapters for fast
unit tests and local development alongside cloud persistence.
