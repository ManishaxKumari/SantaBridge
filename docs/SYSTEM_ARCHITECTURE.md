# System Architecture

This document distinguishes the **implemented local backend** from the
**proposed complete gifting platform**. The service currently uses in-memory
repositories and temporary client-supplied identities. DynamoDB, Cognito,
Lambda, API Gateway, EventBridge, Amplify, a frontend, user addresses, and event
privacy/sharing features are not implemented.

See [Database Design](../DATABASE_DESIGN.md) for the proposed DynamoDB schema,
access patterns, authorization details, transaction plan, and migration path;
see [API Design](../backend/API_DESIGN.md) for current and proposed API
contracts.

## 1. Current and proposed architecture

```mermaid
flowchart TB
  subgraph Implemented[Implemented local application]
    Client[Swagger or HTTP client]
    FastAPI[FastAPI app]
    Routes[Health, event, participant, wishlist, settings, draw, assignment routes]
    Services[Event, participant, wishlist, settings, draw, withdrawal services]
    Repos[Process-local in-memory repositories]
    Match[Pure Python matching and recovery package]
    Tests[Pytest unit and API tests]
    Client --> FastAPI --> Routes --> Services
    Services --> Repos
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
| Services | Implemented | Event, participant, wishlist, settings, draw/reveal/assignment, and withdrawal orchestration. They coordinate in-memory repositories and validate state/ownership using the temporary identity approach. |
| In-memory repositories | Implemented temporarily | Event, participant, wishlist, settings/restrictions/preferences, draw history and idempotent withdrawal metadata. Data disappears at process restart; service locks do not coordinate multiple processes. |
| Matching package | Implemented | Framework- and storage-independent hard constraints, candidate graph, preference scoring, matching, independent validation, and pure recovery. |
| Authentication | Not implemented | Development endpoints accept or resolve forgeable `user_id` values. No Cognito JWT validation exists. |
| User/contact profile and saved addresses | Not implemented | No user registration, phone verification, email verification, or address repository/API exists. |
| Event privacy and address consent | Not implemented | No phone sharing, profile-detail phone endpoint, delivery address consent, or authorized address retrieval exists. |
| Durable storage / AWS | Not implemented | No DynamoDB, Lambda, API Gateway, EventBridge, or Amplify resources/configuration exist. |
| Notifications | Not implemented | Recovery returns participant ID candidates only; no messages are sent. |

### Current routes and services

Current API capabilities include event creation/retrieval; participant join,
roster, and withdrawal; self-service wishlist; self-service preferences and
restrictions; organizer draw generation/reveal; own-assignment retrieval; and
withdrawal recovery before reveal and after reveal. The exact paths and current
development request identity are documented in [API Design](../backend/API_DESIGN.md).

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

These entities are planned, not implemented as persistent records:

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

- **SantaBridgeCore:** events, invitations (digest only), membership, event
  privacy, wishlists, settings, draw metadata, assignment rows, consent history,
  recovery history, audit events, and notification outbox records.
- **SantaBridgePrivate:** Cognito-subject mapping, minimum user profile/contact
  data, and saved addresses. Stricter IAM and KMS access than Core.

The full item key design and access-pattern matrix are in
[DATABASE_DESIGN.md](../DATABASE_DESIGN.md). Physical tables do not map one to
one to the logical entities.

## 6. Privacy and authorization architecture

### Identity mapping

Cognito handles registration/sign-in and OTP verification. The application
stores no OTP. A verified token `sub` maps to one internal user record. The
identity adapter creates a server-side principal; service methods accept that
principal rather than an arbitrary client identity field. The current local
`user_id` approach is only a development convenience and is not secure.

### Phone-number visibility

Phone sharing is a per-event consent separate from address consent. It defaults
off, can be enabled only by the active participant who owns the phone, and is
effective only for a verified number. General roster responses never contain
phone numbers. A profile-detail service checks caller active membership, target
active membership in the same event, verified target phone, and target event
consent. Organizer status grants no bypass; an organizer who is also an active
member is subject to the same check.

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

The current in-memory service uses process-local locks and rollback. This is
not a durable transaction and cannot coordinate multiple workers.

The proposed DynamoDB protocol stages immutable assignment rows under a new
version while the event points to the old version. Matching is independently
validated before staging. A final conditional transaction atomically switches
the event's current version/state, changes draw metadata, marks the previous
version superseded, and records audit/recovery/outbox metadata. Readers first
resolve the event pointer and query only that committed version. A failed stage
cannot replace the old pointer; incomplete staging rows are cleaned up. This
avoids putting an arbitrarily large assignment set into DynamoDB's bounded
transaction item count. The exact strategy and limits are detailed in
[DATABASE_DESIGN.md](../DATABASE_DESIGN.md).

Expected-version conditions prevent stale draws, duplicate reveals, and
competing recovery commits. Membership and consent revisions protect concurrent
updates. Durable idempotency records allow safe retry after a timeout. The
application should not use a distributed lock when conditional state changes
are sufficient.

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
  U->>C: Register and verify mobile with OTP
  C-->>UI: Verified identity token
  UI->>API: Create event or join with invitation code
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
| Amazon Cognito | Signup/sign-in, OTP for mobile, optional email verification, JWT identity | Not integrated |
| API Gateway | HTTPS routing, throttling, JWT authorizer, request size limits | Not configured |
| AWS Lambda | Run API/service code and background consumers | Not configured |
| DynamoDB | Core workflow table and private-data table, conditional writes, Streams | Not configured |
| AWS KMS / IAM | Encryption and least-privilege access to PII and invitation HMAC secrets | Not configured |
| Amazon EventBridge | Route committed notification/outbox events to consumers | Not configured |
| AWS Amplify | Host a future web client | No frontend exists |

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
4. Integrate Cognito JWT validation and subject mapping; remove client-supplied
   identity from production request schemas.
5. Add new sensitive APIs only after service authorization and repository
   consistency tests exist.
6. Deploy with alarms, backups, Streams/outbox recovery, and audit retention;
   run privacy, concurrency, and end-to-end tests before user data is onboarded.

There is no durable current dataset to backfill: all existing records are
in-memory and disappear on process restart. Keep in-memory adapters for fast
unit tests and local development after cloud persistence is introduced.
