# DynamoDB Database Design

**Status: implemented in part and live AWS verified.** Event, Participant, Draw,
Assignment, draw-version history, reveal state, withdrawal-recovery records,
Wishlists, Preferences, Restrictions, Profiles, Saved Addresses, and current
event privacy consent have repository adapters. The AWS account has both
`SantaBridgeCore` and `SantaBridgePrivate` in `ap-south-1`. Private is on-demand,
has string `PK`/`SK`, and uses DynamoDB server-side encryption with the AWS
managed key. Moto tests and uniquely tagged live smoke records cover private
profile/address/consent persistence and current-giver address authorization.
Cognito is manually configured and the SPA uses its existing PKCE path plus
branded direct SRP/email screens. No AWS hosting is deployed, and table IAM is
not yet least-privilege hardened.
This document describes the full proposed platform and marks the currently
implemented key subset below. See [System Architecture](docs/SYSTEM_ARCHITECTURE.md),
[API Design](backend/API_DESIGN.md), and [Roadmap](docs/ROADMAP.md).

## 1. Goals and design choice

The database must support event membership, private participant inputs,
verified identity mapping, event-scoped phone visibility, recipient-controlled
delivery addresses, and versioned draws. It must also ensure that readers see
either the old committed draw or the new committed draw, never a partially
written replacement.

### Single-table versus multiple-table evaluation

| Option | Advantages | Risks for this product |
|---|---|---|
| One table for all records | Fewer tables; flexible event-centric queries; transactional writes can span entity types | A broad application role can reach all PII; harder to separate least-privilege access; one schema/index mix becomes harder to reason about; item collections and hot event partitions need care |
| Separate table per entity | Simple entity-specific shapes and IAM boundaries | Too many tables and indexes to operate; transactions still need cross-table coordination; access patterns often require joins in application code |
| **Two-table proposal** | Event/workflow data is queryable together; direct identifiers and saved addresses sit behind a narrower IAM/KMS boundary | Cross-table reads are service-coordinated; a transaction cannot cover both tables unless both participate in one DynamoDB transaction; requires careful repository boundaries |

**Recommendation:** use two physical tables, not one table per entity. `SantaBridgeCore` stores event workflow; `SantaBridgePrivate` stores user-owned contact details and addresses.

1. **SantaBridgeCore** stores event workflow and private event-scoped records.
   It contains identity references, not phone numbers or postal addresses.
2. **SantaBridgePrivate** stores user contact details, addresses, and per-user
   event consent. It currently uses the AWS-managed DynamoDB KMS key. A narrower
   application role and customer-managed key remain a future security task.

Both tables can participate in DynamoDB transactions. Application routes and
clients receive no direct table credentials; only backend service roles access
the tables. Separate tables reduce blast radius but are not, by themselves, an
authorization system.

## 2. Key conventions

The following examples define the proposed `SantaBridgeCore` primary key as
`PK` (partition key) and `SK` (sort key). Secondary-index attributes are
optional; the Events and Participants implementation in this milestone uses
strongly consistent base-table reads and no GSI. All IDs
are opaque random identifiers. Timestamps use UTC ISO-8601 strings. Version
numbers are integers.

Core event rows use `PK = EVENT#{event_id}` to keep membership and workflow
queries event-scoped. A single high-volume event can become a hot partition; use
pagination, bounded write rates, and load tests. If event sizes or write rates
grow beyond this pattern, shard member/assignment partitions while preserving
the event version-pointer protocol.

The `SantaBridgePrivate` table uses `PK` and `SK` as well:

- User profile: `PK = USER#{cognito_sub}`, `SK = PROFILE`.
- Saved address: `PK = USER#{cognito_sub}`, `SK = ADDRESS#{address_id}`.
- Event privacy: `PK = USER#{cognito_sub}`,
  `SK = EVENT#{event_id}#PRIVACY`.
- No separate Cognito mapping item is needed: the immutable Cognito `sub` is
  the application profile key.

### Currently implemented key subset

Both tables are provisioned in the AWS account. They use string `PK` and `SK`
attributes. Private profile, address, and consent rows use no secondary index:

- Profile: `USER#{sub}` / `PROFILE`.
- Address: `USER#{sub}` / `ADDRESS#{address_id}`.
- Privacy: `USER#{sub}` / `EVENT#{event_id}#PRIVACY`.

Current Core records use no secondary indexes for these entities:

- Event: `PK=EVENT#{event_id}`, `SK=META`.
- Participant: `PK=EVENT#{event_id}`, `SK=MEMBER#{participant_id}`.
- Unique membership guard: same event PK, `SK=USER#{user_id}`.
- Participant ID lookup: `PK=PARTICIPANT#{participant_id}`, `SK=MEMBERSHIP`.

The guard makes duplicate joins a conditional-write conflict. The ID lookup
preserves the existing `set_status(participant_id, status)` method without a
scan or eventually consistent GSI. The three membership records and the event
active-count increment are written in one `TransactWriteItems` request. A
strongly consistent query on the event partition lists members. This is a
specific implementation refinement to the original GSI-based logical proposal;
other proposed entities and the Private table are not part of this milestone.

### Shared row attributes

`entity_type`, `schema_version`, `created_at`, and `updated_at` support
serialization and migrations. Records should not duplicate display names,
phone numbers, or addresses into event, draw, assignment, audit, or notification
items. Avoid storing secrets in logs, traces, exception strings, or event
payloads.

## 3. Entity schema proposal

Logical entities below may map to item types in the two tables rather than
separate tables. Retention is a proposal that needs product and legal review.

| Entity / table | PK / SK | Important attributes and relationships | Retention and deletion |
|---|---|---|---|
| User profile / Private | **Implemented:** `USER#{cognito_sub}` / `PROFILE` | Full name, E.164 mobile number, onboarding flag, address revision, timestamps. Email is sourced from verified signed Cognito ID token and is not duplicated here. Mobile is unverified; API returns `mobile_verified=false`. | Profile/address deletion lifecycle and retention period are not implemented; product/legal retention decision remains open. |
| Cognito identity mapping / Private | Not a separate item | Cognito `sub` is used directly as the user partition key; no client-supplied internal `user_id` mapping is needed for these APIs. | Account linking/migration from old development IDs remains future work. |
| User address / Private | **Implemented:** `USER#{cognito_sub}` / `ADDRESS#{address_id}` | Label, recipient name, 1–3 address lines, city, state, postal code, country code, default flag, version, timestamps. Address content is not copied into event rows. | Owner may edit/delete. Edit increments version and invalidates old consent. Delete returns conflict until the owner revokes stored consent selecting that ID. |
| Event / Core | `EVENT#{event_id}` / `META` | Organizer `user_id`, name, budget amount/currency, join/wishlist deadlines, `join_deadline_epoch` for conditional join checks, `status`, `draw_version`, active participant count, participant roster revision, optional capacity, creation/update timestamps, and `schema_version`. | Organizer close/delete policy unresolved. Keep metadata while active; delete/anonymize under approved retention policy. |
| Deadline milestone / Core | `EVENT#{event_id}` / `DEADLINE#{JOIN\|WISHLIST}` | **Implemented:** event ID, milestone kind, exact scheduled deadline, and processed timestamp. One-time EventBridge Scheduler delivery uses `attribute_not_exists(PK)` for idempotency; stale/missing event schedules no-op. This marker does not change event state or trigger a draw. | Retain with event workflow metadata, then apply the event's eventual retention policy. |
| Event invitation / Core | **Implemented:** lookup `INVITE#{sha256_digest}` / `META`; event index `EVENT#{event_id}` / `INVITATION#{invitation_id}` | Store invitation ID, event ID, digest, creator, expiry epoch/time, revoked state, and timestamps. Organizer listing queries the event index and projects only ID, timestamps, and revoked state; it never returns the code or digest. Raw high-entropy code is returned once and never stored. Codes can be reused until expiry/revocation; use-count caps are not implemented. | Expiry is checked at use time; TTL cleanup is not configured. Retention/cleanup policy remains open. |
| Invitation rate limit / Core | **Implemented:** `RATE#INVITATION#{sha256(subject_and_action)}` / `COUNTER` | Atomic fixed-window `window_start_epoch` and `request_count`; one row per verified subject and action. Conditional updates enforce limits without scans. | Old window rows are overwritten on the next request; no TTL is required. Per-IP limiting and abuse monitoring remain future work. |
| Participant / Core | `EVENT#{event_id}` / `MEMBER#{participant_id}` | Internal participant ID, `user_id`, display name, active/withdrawn status, `joined_at`, `updated_at`, and `withdrawn_at` when withdrawn. Event member rows are queried directly and strongly consistently. | Preserve minimal historical membership for draws/audit, then anonymize/delete by retention policy. Companion guard and ID lookup rows support repository methods. |
| Membership uniqueness guard / Core | `EVENT#{event_id}` / `USER#{user_id}` | Participant ID and creation time. Written in the same transaction as membership. Prevents one user joining the same event twice with a strongly consistent direct key. | Delete only when membership is fully removed and no event history requires the identity link. |
| User event indexes / Core | **Implemented:** `USER#{cognito_sub}` / `EVENT#{event_id}` for membership; `USER#{cognito_sub}` / `OWNED#{event_id}` for organizer ownership | Membership row has participant/event IDs, display name, status, and join time; owned row has event ID and creation time. Membership is written with the participant transaction; owner index is written transactionally with event creation. My Events merges both, returning a single item when organizer is also a member. | Membership status updates transactionally on withdrawal. Idempotent `backend/scripts/backfill_user_event_indexes.py` scans legacy Core rows and conditionally inserts only missing indexes; dry-run is default. |
| Participant ID lookup / Core | `PARTICIPANT#{participant_id}` / `MEMBERSHIP` | Event ID and user ID mapping. Written transactionally with the member and uniqueness guard; lets the current `set_status(participant_id, ...)` interface find its event row without a scan/GSI. | Delete with its membership only when no retained event history requires the identity link. |
| Event privacy settings / Private | **Implemented:** `USER#{cognito_sub}` / `EVENT#{event_id}#PRIVACY` | Independent `share_phone` and `share_address`; selected address ID and pinned address version; revision and changed time. API defaults both to false. Conditional writes reject stale revisions and address-version races. | No append-only consent history yet. Current row is retained; deletion/account lifecycle and retention need a product/legal decision. |
| Wishlist / Core | `EVENT#{event_id}` / `WISHLIST#{participant_id}` | **Implemented:** one bounded document per participant with `user_id`, submitted flag, and up to 50 items. `product_name` is required; details, participant-estimated price, preferred maximum price, Amazon.in product URL, ASIN, and image URL are optional. Each item stores event currency and a budget-filtered Amazon search URL. Discovery stores its query, event budget cap, and search URL. Writes condition-check the open event and active membership; reads resolve `USER#{user_id}` and fetch only that member's row. No Amazon catalog data is currently fetched. Legacy rows remain readable because added fields are optional and default to null; no backfill is required. | Private; delete/anonymize after event retention period. Schema limits item count and field lengths, but no explicit byte-size preflight is implemented; stay below DynamoDB's 400 KB item limit. |
| Preferences / Core | `EVENT#{event_id}` / `SETTINGS#PREFERENCES#{participant_id}` | **Implemented:** preferred giver IDs and update time. IDs remain in receiver → preferred givers form expected by matching. Writes condition-check open event and active membership. | Private soft input; delete/anonymize after event retention. Never put values in logs. |
| Restrictions / Core | `EVENT#{event_id}` / `SETTINGS#RESTRICTIONS#{participant_id}` | **Implemented:** forbidden giver IDs, forbidden recipient IDs, and update time. Service retains existing directed edge semantics. Writes condition-check open event and active membership. | Private hard input; delete/anonymize after event retention. Never put values in logs. |
| Draw version / Core | `EVENT#{event_id}` / `DRAW#{version: 10-digit padded}` | **Implemented:** version, state (`staging`, `drawn`, `revealed`, `superseded`, `failed`), active participant ID snapshot/count, hard forbidden-pair snapshot, soft preferred-giver snapshot, generation time, assignment count, staging expiry, superseded version. No assignment map. The event `META.draw_version` remains the current pointer. | Previous versions are preserved. Disclosed assignments cannot be undisclosed. Staging records are excluded from reads; failed/expired staging records can be removed with the repository cleanup operation after verifying the event pointer remains older. |
| Assignment / Core | `EVENT#{event_id}` / `DRAW#{version: 10-digit padded}#GIVER#{participant_id}` | **Implemented:** one giver ID and one recipient ID per row, with event/version fields. No names, address, or wishlist. Strongly consistent direct read is available for one giver; full version read uses an event-partition query. | Sensitive service-only data. Normal retrieval resolves the event's latest version and only reads the requesting active giver's row. Retain superseded rows under the event-history policy. |
| Address consent history / Core | **Planned; not implemented** | Proposed append-only consent transitions with event/version and actor IDs. Current consent only lives in the Private row. | Define retention and audit access before adding this entity. |
| Recovery history / Core | `EVENT#{event_id}` / `RECOVERY#{participant_id}` | **Implemented subset:** withdrawn participant ID, development `user_id`, expected prior version, and serialized safe recovery response (scenario, versions, counts, changed/affected/notification-candidate IDs). No recipient names or assignment pairs. The participant key makes repeat withdrawal requests idempotent for the current API. | Retention/deletion policy is not set. A future operation-ID model is needed for multiple recovery operations per participant and audited retries. |
| Audit log / Core | `EVENT#{event_id}` / `AUDIT#{timestamp}#{audit_id}` | Actor user/participant ID, action, target entity IDs, timestamp, request/correlation ID, outcome, minimal old/new consent flags. Never include phone, address, OTP, raw invite code, wishlist text, or assignment pairs. | Define fixed retention and access review; deletion/anonymization policy must be decided. |
| Notification record / Core | `EVENT#{event_id}` / `NOTIFICATION#{notification_id}` | Recipient participant ID, template key, event/version, idempotency key, queue state, attempt count, timestamps. No recipient name, address, assignment pair, or sensitive message body. | Delete after delivery/retry and defined audit period; operational payload must be minimal. |

### Relationship summary

- One user can own multiple saved addresses and join many events.
- One event has many participant records. A participant row is the event-scoped
  membership joining one user to one event.
- Each participant has one current event privacy row, one current settings row,
  and at most one current wishlist document (with bounded item children if
  needed).
- An event has many immutable draw versions; each version has one assignment
  item per active giver.
- The event `META.draw_version` is the authoritative current-version pointer.
- Address consent is independent of phone sharing and points to a user-owned
  saved address; it does not copy address content into event storage.

## 4. Access-pattern matrix

| Access pattern | Key/index strategy | Authorization and consistency |
|---|---|---|
| Resolve Cognito caller to internal user | Private `COGNITO#{sub}` / `USER` | Only auth/service role; strongly consistent base-table read. Missing/disabled mapping denies access. |
| Read/update own profile | Private `USER#{user_id}` / `PROFILE` | Verified Cognito subject must map to that exact user; no arbitrary user ID selector. |
| List/read/create/update/delete own saved addresses | Private `USER#{user_id}` with `ADDRESS#...` | Owner only. For delivery, address must also be consented for the event and selected as current. Strongly consistent direct read for authorization. |
| Create/revoke invitation | Core `INVITE#{digest}` / `META` plus `EVENT#{id}` / `INVITATION#{id}` | Organizer only. Create writes both rows in a transaction; revoke conditionally updates both. Raw code is returned once. Authenticated-subject limits: 5 creates/hour and 10 revocations/hour. |
| Resolve invitation code | Direct Core `INVITE#{digest}` / `META` read | Authenticated caller; validate expiry, revocation, and joinable event state. Invalid states share a non-enumerating response. Limit: 30 attempts/minute per subject. |
| List my events | Query `USER#{sub}` partition for `EVENT#` and `OWNED#` prefixes; direct event reads | Authenticated Cognito `sub`; merges participant and organizer roles with no scan. Legacy indexes require one-time conditional backfill. |
| Join event / prevent duplicate membership | Implemented transaction: event `META`; `MEMBER#{participant_id}`; `USER#{sub}` uniqueness guard; `PARTICIPANT#{participant_id}` / `MEMBERSHIP`; `USER#{sub}` / `EVENT#{event_id}` index; invitation condition check | Authenticated Cognito `sub` plus valid invite. Conditional transaction verifies event open/deadline, invite not revoked/not expired/same event, and unique membership; atomically adds member/guard/lookup/user-index rows and increments event count. No capacity field currently exists. |
| List event members | Query `EVENT#{id}` with `MEMBER#` prefix | Caller must be an active event member or organizer. Return public roster fields only; do not return user IDs, phone, address, preferences, wishlist, or assignments. Phone stays hidden from this response even with consent. |
| Read a member profile / shared phone | Direct target `MEMBER` + target `PRIVACY` + Private user profile | Caller must be an active member of the same event; target must be active; target's verified phone must exist and event phone consent must be true. Organizer has no bypass; if organizer is an active member, same peer rule applies. Use a transactionally consistent read or recheck before response. |
| Update own phone sharing | Event `PRIVACY#{caller_participant}` | Caller must be the same active participant; only verified phone can be shown. Consent is scoped to this event and defaults false. Conditional revision prevents lost updates; audit consent change. |
| Update own address sharing / revoke | Event privacy current row + address-consent audit item | Caller must own the active membership and selected address. `share=false` immediately revokes; `share=true` requires an owned valid address. Conditional consent revision; audit without address content. |
| Read/write own wishlist and settings | Wishlist direct key after `USER#{user_id}` membership lookup; settings direct participant keys or event-prefix query | Service must resolve verified caller to active same-event participant; event state/deadline checks; wishlist API read is user-scoped and direct. Settings matching query is service-only and constrained to that event partition. Current API identity remains forgeable development `user_id`. |
| Generate/reveal draw | Event `META`, `DRAW#version`, all staged assignments | Organizer only; organizer never receives mapping. Current adapter conditionally creates a staging header, writes each assignment with conditional `PutItem`, verifies exact giver set/count, then transactionally switches `EVENT/META` and draw state. Reveal conditionally updates event and draw state in one transaction. |
| Read own assignment | Current `EVENT META.draw_version`, active membership, latest draw header, direct `DRAW#version#GIVER#caller` read | Caller maps to active same-event participant; event/draw must be revealed and current. Strongly consistent reads; no arbitrary giver/version; the service validates roster and that the returned edge is not self/forbidden. |
| Read authorized delivery address | Current event/version, caller membership, own assignment, recipient member, recipient privacy/consent, recipient address in Private | Caller must be the active assigned giver in latest revealed version; recipient active; consent on and selected address still belongs to recipient. No organizer bypass and no phone/email returned by this endpoint. Resolve with transactionally consistent reads; do not cache. |
| Withdraw and recover | Event current pointer, membership, draw snapshot, staged next-version assignments, recovery record | Caller must be the active participant withdrawing self; compare-and-swap current version and membership state. Current transaction publishes the next version, supersedes prior draw, marks participant withdrawn, updates active count, and writes recovery metadata. Reveal state is preserved. Retry uses the participant-keyed recovery record. |
| Review event audit / history | Event partition audit/version records | Organizer may see operational metadata only if product policy permits, never assignment pairs, private data, or address contents. Support/admin access is separately privileged and audited. |

### Entity-level access and authorization map

This map makes ownership and service access explicit for each logical record.
Access is through backend repository operations; clients never receive DynamoDB
credentials.

| Entity | Read/write access pattern | Authorized actor / service |
|---|---|---|
| User profile | Direct profile read/update by internal user ID | Owning verified Cognito principal; auth/profile service |
| Cognito identity mapping | Resolve Cognito `sub` to internal user ID; conditional creation/disable | Authentication service role only; never a client-selected lookup |
| User address | Query address collection; direct address read/update/delete | Owner only for general CRUD; assignment service may read one selected address only after all event consent checks |
| Event | Direct `META` read; conditional create, state/count/version update | Active member for permitted event detail; organizer for event configuration/draw operations; service role enforces field-level rules |
| Invitation | Organizer creates/revokes; join service resolves digest and validates status/use | Organizer for management; join service only for token validation; raw code holder can request join but is not authenticated by code |
| Participant | Query event roster; direct member lookup; status transitions | Event member/organizer sees roster-safe fields; owner can change own membership; draw/recovery services read roster and update status |
| Membership guard | Conditional create during join; lookup for duplicate prevention | Join service only; not returned through APIs |
| Event privacy settings | Owner read/update; profile/address authorization reads target consent | Participant may access/update own row; profile/address service may read target setting only to enforce consent |
| Wishlist | Owner read/write; matching/gift view service reads only under approved assignment policy | Owner for editing and self-read only; no other participant or organizer access under the current privacy requirement |
| Preferences/restrictions | Owner read/write; matcher service reads event settings for draw | Owner for self-service; matching service role for draw/recovery; never roster-visible |
| Draw version | Stage, finalize, reveal, supersede, or inspect current metadata | Draw service role; organizer can request actions but receives metadata, not internal rows |
| Assignment | Put immutable giver row; read current giver's row only | Draw service role for writes; assignment service for authorized current giver read; no organizer or arbitrary participant access |
| Address consent history | Append on each consent change; limited audit lookup | Privacy service writes; security/audit role reads under explicit audit policy; participant may see their own current setting, not internal audit data by default |
| Recovery history | Append operation/version/count metadata; read for idempotent retry or audit | Withdrawal service only for write/retry; audit role under policy; no assignment pairs or recipient names in API output |
| Audit log | Append-only event record; restricted event investigation query | Service role writes; separately privileged and audited operations role reads; organizer has no automatic access to sensitive audit details |
| Notification record | Create idempotent outbox entry; worker updates delivery state | Workflow service writes; notification worker reads/updates by recipient participant ID; no address/phone or recipient-name content |

Avoid GSI reads for authorization decisions because GSIs are eventually
consistent. Use direct keys and strongly consistent base-table or transactional
reads. GSIs are for discovery/listing only; reauthorize from canonical records
before returning sensitive data.

## 5. Invitation-code security

- Generate at least 128 bits of cryptographically secure random entropy. Encode
  for copy/paste and show the raw code only once to the organizer.
- Store a keyed HMAC digest (key held in Secrets Manager/KMS) or a SHA-256 digest
  of a sufficiently high-entropy code; never store raw codes in DynamoDB, logs,
  analytics, or notifications.
- Accept the code in a POST body, not a URL path/query that may enter browser,
  proxy, and access logs. Redact request bodies from logs.
- Expiry, revocation, and per-subject fixed-window rate limits are implemented.
  Optional use limits, per-IP limits, and abuse monitoring remain future work.
  A code grants permission to request joining, not identity or membership by
  itself; Cognito identity and event capacity/state are still checked.
- Bind join to a transaction that condition-checks invite validity, event open
  state/deadline/capacity, and absence of the membership guard.
- Rotation creates a new code and revokes the old digest. Decide whether codes
  are reusable, one-time, or capped before launch.

## 6. Privacy and consent rules

### Identity and personal data

Cognito performs sign-in and OTP verification. The app must not implement or
store OTP values. The verified Cognito `sub` maps to an internal `user_id` in a
conditional mapping row. Prefer Cognito-managed verified phone/email claims;
copy a phone into the private vault only if required for display or product
needs. Encrypt phone and address fields at rest with KMS, use TLS, restrict
decrypting roles, redact observability data, and never use phone/email as
partition keys or public IDs.

Collect a phone number because the journey requires it, but do not require email
unless product policy changes. Email verification is optional. Address records
should contain only delivery-required fields; validate country-specific formats
without keeping unnecessary metadata.

### Event-specific phone visibility

`share_phone` is event scoped, independent for each membership, and defaults to
false. An active target participant can turn it on. The collected mobile number
is unverified contact information; the contact response states
`mobile_verified=false`. The normal roster never includes phone numbers.
An authorized profile-detail call returns the number only when the caller is an
active member of the same event and target consent is true. Organizers receive
no implicit bypass. If an organizer is also an active member, the same explicit
consent and active-membership checks apply.

### Event-specific delivery-address consent

`share_address` is separate from phone visibility and defaults false.
When enabled, the participant must select one of their saved addresses. Store
the address ID in event privacy state, not the address content. The address is
available only after the latest draw is revealed, to the active giver currently
assigned to that recipient in that latest version. It is never available to an
organizer merely by role, the event member list, other participants, or a
superseded giver.

Consent can be changed or revoked by the recipient at any time. Revocation
prevents subsequent reads; address changes are reflected on future retrievals.
On recovery, authorization is recalculated from the new assignment and current
consent. A former giver loses access as soon as the new version commits; a new
giver gains access only if consent remains enabled. Do not snapshot/share an
address in a notification. Previously viewed or copied data cannot be recalled.

## 7. Draw, recovery, and concurrency strategy

DynamoDB `TransactWriteItems` supports atomic conditional publication but has a
100-item transaction limit and item-size limits. **The current adapter uses**
immutable staging plus a conditional version pointer:

1. Read the event state/version and active roster. Record an operation ID and
   expected version. Generate assignments using the existing matching package
   and independently validate them.
2. Conditionally create a draw header in `staging`, then write one assignment
   using conditional `PutItem` per giver. `BatchWriteItem` is not used because
   it cannot enforce per-row uniqueness. The stage is unavailable to normal
   repository reads.
3. Query the staged assignment prefix strongly consistently and verify both
   the exact giver set and expected count. Set the header's verified count only
   after that check. If staging fails, mark the header `failed`; the current
   version pointer remains unchanged.
4. For the initial draw, a 2-action transaction conditionally updates
   `EVENT/META` only if both draw version and participant roster revision still
   match the values observed around roster loading, then promotes the new header
   to `drawn`. Participant joins and status changes increment this revision in
   their transaction. For reveal, a 2-action
   transaction updates both event and draw state. For withdrawal recovery, a
   5-action transaction updates the event pointer/count, withdraws the member,
   promotes the new header, supersedes the old header, and writes a recovery
   record. The recovered version stays `drawn` before reveal or `revealed` after
   reveal. This transaction does not write notification outbox/audit rows; those
   are future work. Conditions protect against simultaneous/stale operations.
5. Readers first resolve the event's current version and state, then read only
   assignment rows for that version. Staged and superseded rows are never
   returned by normal routes.

The final transaction is bounded because it changes metadata rows, not every
assignment. A draw can have more than 100 assignment rows; they become the
current version only through the atomic pointer transition. Reads must not query
an uncommitted version. Current recovery idempotency is keyed by participant ID
(one saved recovery per withdrawn participant), rather than a general operation
ID. If a client loses the response after commit, a repeat withdrawal can return
the recorded safe response. A repeated draw request with a stale expected
version gets a conflict; it does not create another published version. Persist
no complete assignment mapping in event metadata.

Unfinished staging headers receive a 24-hour expiry timestamp. Caught write
failures trigger best-effort immediate cleanup from the service. If the process
stops before it can do that, no TTL policy is enabled on the existing AWS table;
cleanup is an explicit repository maintenance operation that rechecks the event
pointer, tombstones only `staging`/`failed` versions, and removes assignment
rows in batches. It is not currently scheduled automatically. A very large roster/restriction/preference snapshot can exceed
DynamoDB's 400 KB per-item limit; the current adapter does not yet split those
snapshots into child records or impose an application-level size cap.

For reveal, atomically check event version/status and update draw/event status.
For recovery, preserve the existing behavior: before reveal, rematch then
require another reveal; after reveal, preserve as many valid previous pairs as
possible and keep the new version revealed. Mark the old version superseded but
retain history. Previously disclosed information cannot be made secret again.

Use optimistic concurrency (`draw_version`, membership revision, consent
revision, and condition expressions) rather than a distributed lock. For
membership capacity, conditionally increment active count in the join
transaction. For event operations that cannot be resolved by a bounded
transaction, use an operation state machine with idempotency and reconciliation;
do not claim cross-service atomicity with EventBridge.

## 8. Audit, notifications, and retention

Audit records capture who did what, to which event/participant/version, when,
and the outcome. Avoid storing assignment pairs, names of assigned recipients,
postal addresses, phone numbers, wishlist text, raw invitation codes, or OTPs.
Audit reads are separately authorized and themselves audited.

Notification records are an outbox keyed to participant IDs, event/version,
template key, and idempotency key. A DynamoDB Streams consumer can hand off
committed outbox items to EventBridge; a Lambda consumer handles retries and
delivery. The message says an assignment changed and links back to the
authenticated app. It must not contain recipient names or assignment pairs.
This design avoids assuming an atomic transaction between DynamoDB and
EventBridge.

Define retention periods before production. TTL may clean expired invitations,
staging records, and delivered notification work, but TTL is asynchronous and
must never be used as an authorization check. Version history retention must
balance the product's audit needs with assignment privacy and data minimization.
Account deletion requires a policy for historical event references: erase
personal contact data, and either delete or irreversibly pseudonymize old
membership and audit references where legally allowed.

## 9. Migration from current in-memory repositories

Events, Participants, Invitations, Draws, Wishlists, Preferences, Restrictions,
Profiles, Saved Addresses, and current event privacy settings have DynamoDB
adapters. New membership writes include a `USER#{sub}` event index for My Events,
and event creation writes an organizer-owned index. The conditional backfill
script supports read-only preview and idempotent index creation. On 2026-12-20,
live verification in `ap-south-1` passed and the preview found zero event rows,
zero participant rows, and zero missing indexes. No backfill writes were needed.

Run the migration from `backend/` after authenticating with the AWS CLI and
confirming the intended account and `ap-south-1` region:

```powershell
$env:AWS_PROFILE = "AnirbanBanerjee"
$env:AWS_REGION = "ap-south-1"
$env:DYNAMODB_TABLE_NAME = "SantaBridgeCore"
python scripts/backfill_user_event_indexes.py       # read-only preview
python scripts/backfill_user_event_indexes.py --apply # add missing rows only
python scripts/backfill_user_event_indexes.py       # confirm missing=0
```

The AWS smoke script `scripts/verify_aws_dynamodb.py` creates uniquely named
temporary event, membership, invitation, and rate-limit rows, verifies
repository reinitialization, My Events role merging, and invitation
resolve/revocation/limit behavior, then deletes only the keys it created. It
passed against the existing table in `ap-south-1` on 2026-12-20. It also runs
the existing draw, recovery, wishlist, and settings persistence checks.

1. **Freeze repository interfaces:** keep service operations expressed through
   repository protocols, not boto3 calls. Add contracts for user identity,
   addresses, invitations, privacy consent, draw staging, and transaction commit.
2. **Finalize schemas and access patterns:** review this proposal, set size and
   capacity limits, decide retention/consent behavior, and define migrations.
3. **Validate the current adapters:** start DynamoDB Local and run manual
   service workflows plus concurrency tests. Moto repository tests already run
   without AWS. Keep in-memory adapters for business-logic tests.
4. **Add Cognito identity mapping:** authenticate at API Gateway/Lambda or FastAPI
   middleware, validate JWT issuer/audience/signature, map `sub` to internal
   `user_id`, remove client-supplied identity from production schemas.
5. **Backfill only if real data exists:** current data is process memory and is
   not durable, so there is no production dataset to migrate. If pilot data is
   introduced, export with a one-time script, validate row counts and references,
   and never log PII or assignment content.
6. **Shadow-read and compare:** while development remains safe, compare
   in-memory/service results to DynamoDB in a non-production test environment.
   Do not dual-write production data without idempotency and reconciliation.
7. **Switch writes behind a feature flag:** deploy tables, IAM, KMS, backups,
   alarms, and streams; switch repository binding; validate draws, recovery,
   consent revocation, and access paths end to end.
8. **Remove memory adapter only after verification:** retain it for unit tests
   and local development if useful; never silently fall back to memory in a
   deployed environment.

## 10. Unresolved decisions

- Are invitation codes reusable, one-use, capped, expiring, and/or revocable?
- What are the exact event capacity, maximum roster, wishlist item, and address
  size limits? These affect hot partitions and transaction/load behavior.
- Which countries and address fields are supported, and may an address label be
  edited while selected for an active event?
- Should phone sharing require a verified phone at join time or may consent be
  saved and become effective after verification?
- Does phone consent stay enabled after withdrawal, or should withdrawal
  automatically revoke it for that event?
- Can a recipient revoke address consent after reveal? This proposal says yes,
  immediately for future reads.
- What happens if the selected saved address is deleted or changed during an
  event? This proposal blocks deletion until consent is revoked or replaced.
- Should a new giver receive an address after recovery if the recipient's
  consent remains enabled, or should recovery require fresh consent? The
  current proposal allows it and records a new assignment version; product
  approval is required.
- How long are draw assignments, consent history, recovery history, audit logs,
  and notification records retained? What account erasure obligations apply?
- Does the organizer count as an event member for member-profile phone access?
  Proposal: only when they have an active participant record; role alone grants
  nothing.
- Do we need separate support/admin access, and what approval/audit controls
  govern it?
- What is the expected maximum event size and write rate? Very large rosters may
  require sharded assignment partitions and a different pointer/staging scheme.
