# System Architecture

This document separates the **implemented matching package, health route, and
basic event management** from the **proposed application architecture**. Event
storage is temporary and in memory. No frontend, durable database,
authentication, AWS integration, or notifications exist in the repository today.

## Current and proposed architecture

```mermaid
flowchart TD
    subgraph Current[Implemented today]
        Tests[Pytest matching and recovery tests] --> Matching[Python matching package]
        FastAPI[FastAPI app] --> Health[Health route]
        FastAPI --> EventRoutes[Event routes]
        EventRoutes --> EventService[Event service]
        EventService --> MemoryRepo[In-memory event repository]
        Matching --> Constraints[Constraint validation and candidate graph]
        Matching --> Scoring[Preference scorer]
        Matching --> Match[Augmenting path or Hungarian matcher]
        Matching --> Recovery[Withdrawal workflows]
        Matching --> Validator[Independent assignment validator]
    end

    subgraph Proposed[Planned application architecture]
        UI[React frontend] -->|HTTPS JSON| Routes[FastAPI route layer]
        Auth[Amazon Cognito] -->|JWT identity| Routes
        Routes --> Service[Service layer]
        Service --> MatchingService[Existing matching package]
        Service --> Repository[Persistence adapter]
        Repository --> Database[(Database: DynamoDB proposed)]
        Routes -->|own assignment only| UI
        Hosting[Amplify hosting proposed] -. hosts .-> UI
        Gateway[API Gateway proposed] -. routes .-> Routes
        Lambda[Lambda proposed runtime] -. runs .-> Routes
    end
```

The future hosting/runtime arrows illustrate a proposed AWS direction, not a
deployed system. The API design is documented in
[backend/API_DESIGN.md](../backend/API_DESIGN.md).

## Component responsibilities

| Component | Status | Responsibility |
|---|---|---|
| React frontend | Planned | Event and participant workflows; never decide assignments |
| FastAPI health route | Implemented | Basic process liveness only |
| Event routes | Implemented | Create and retrieve events at `/api/v1/events` |
| Event service | Implemented | Create IDs/timestamps, retrieve events, raise missing-event error |
| In-memory event repository | Temporary | Process-local; all events are lost at restart |
| Authentication | Not implemented | Local event creation uses configured development identity |
| Other business routes/services | Planned | Participants, draw, assignment, and recovery API workflows |
| Matching package | Implemented | Build valid edges, find assignments, validate outputs, handle withdrawals |
| Repository/database | Planned | Persist event state and versioned data with controlled access |
| Cognito | Proposed | Identity provider; no integration yet |
| AWS hosting/runtime | Proposed | Amplify, API Gateway, Lambda, DynamoDB; nothing deployed |

### Frontend and backend communication (proposed)

The frontend will call versioned JSON endpoints over HTTPS. It will send user
inputs and display service responses, but will never send or choose a complete
assignment map. Authentication context will identify the caller. Route handlers
will pass that identity into services; services will authorize before accessing
private event data.

### Route, service, algorithm, and persistence boundaries

- **Routes** own HTTP and Pydantic request/response serialization. They do not
  perform matching or persistence decisions.
- **Services** enforce event state, ownership, deadlines, draw versions, and
  transaction boundaries. They translate user-level constraints into directed
  participant ID pairs.
- **Matching algorithms** are the existing pure Python functions. They do not
  know about users, events, HTTP, or storage.
- **Persistence** is not implemented. A future repository must support safe
  versioned writes, assignment privacy, and preservation of revealed history.

## Implemented matching architecture

| Module | Current responsibility |
|---|---|
| `constraints.py` | Validates participant IDs and directed forbidden pairs; defines `MatchingError` |
| `graph_builder.py` | Builds giver-to-recipient candidates after excluding self and forbidden edges |
| `preference_scorer.py` | Converts `receiver_id -> preferred giver IDs` into sparse `(giver, receiver) -> 1` scores |
| `matcher.py` | Uses randomized augmenting paths without preferences; uses Hungarian maximum-weight matching when preferences are supplied |
| `validator.py` | Independently checks complete one-to-one assignments, self edges, and forbidden edges |
| `recovery.py` | Provides the three pure withdrawal workflows and metadata |

### Hard-constraint workflow

1. `validate_constraints` checks non-empty unique string IDs and that each
   forbidden pair refers to participants.
2. `build_candidate_graph` creates a candidate list for each giver, excluding
   self-edges and forbidden directed edges.
3. Without preferences, `generate_assignment` shuffles candidates and searches
   for a perfect matching using augmenting paths. It processes givers with fewer
   candidates first. Worst-case time is O(VE) for this implementation.
4. If it cannot cover all givers, it raises `MatchingError`; no partial mapping
   is returned.
5. `validate_assignment` independently checks the result before return.

### Soft-preference workflow

The input maps each receiver to preferred givers. For example,
`{"A": ["C"]}` scores `C → A`, not `A → C`. Preferred eligible edges score 1;
ordinary eligible edges score 0. The Hungarian algorithm solves the square
maximum-weight assignment in O(n³) time and O(n²) space. Candidate rows/columns
are shuffled to support seeded reproducibility and variation among ties; this
does not promise uniform sampling over all optimal matchings. Forbidden edges
remain excluded by the candidate graph and are rejected if selected by the
penalty-based Hungarian formulation, which also detects impossible graphs.

Scores are currently binary and equal-weight. There is no priority scale,
fairness objective, benchmark, or proof of uniform tie distribution.

### Withdrawal workflow

```mermaid
flowchart TD
    Withdraw[Participant withdrawal] --> State{Draw state?}
    State -->|No draw| Before[withdraw_before_draw]
    State -->|Generated, unrevealed| Unrevealed[withdraw_before_reveal]
    State -->|Already revealed| Revealed[recover_after_reveal]
    Before --> Filter[Remove withdrawn IDs from giver and recipient sets]
    Unrevealed --> Filter
    Revealed --> Filter
    Filter --> Valid[Generate and independently validate a complete matching]
    Revealed --> Preserve[Score each still-active, still-allowed old edge as 1]
    Preserve --> Weighted[Existing Hungarian matcher maximizes preserved old edges]
    Weighted --> Valid
    Valid --> Metadata[Return new assignment plus separate recovery metadata]
```

Before draw, the normal matcher makes the first draw. Before reveal, a fresh
draw supersedes the old version without optimizing for retaining its pairs.
After reveal, old edges are usable only if both endpoints remain active and
the edge remains allowed under current hard constraints. Synthetic one-point
preferences make the Hungarian matcher maximize the count of preserved giver
assignments globally. Recovery is O(n³) time/O(n²) space for n active members.

Recovery assumes a previous complete one-to-one assignment without self edges
and a non-negative integer draw version. “Changed” counts active givers whose
recipient changed. “Affected” includes withdrawn IDs and endpoints of changed
old/new edges. Notification candidate IDs are active givers whose assignment
changed. The module neither sends notifications nor persists or retains draw
history; callers must keep history and expose only the latest version.

## Data flow

```mermaid
sequenceDiagram
    participant P as Participant
    participant UI as Planned frontend
    participant R as Planned FastAPI route
    participant S as Planned service
    participant M as Implemented matcher
    participant DB as Planned persistence
    P->>UI: Submit restrictions, preferences, wishlist
    UI->>R: Authenticated request
    R->>S: Validated input + caller identity
    S->>DB: Load active roster and private inputs
    S->>M: IDs + directed forbidden pairs + optional preferences
    M-->>S: Full mapping or MatchingError
    S->>DB: Persist complete version atomically
    DB-->>S: Commit result
    S-->>R: Safe metadata
    R-->>UI: No full draw mapping
    P->>R: GET own assignment
    R->>S: Caller identity + event
    S->>DB: Current revealed row for caller only
    DB-->>S: One giver's assignment
    S-->>R: Authorized response
    R-->>P: Own recipient and permitted wishlist
```

## Proposed data model (not implemented)

These logical entities restate concepts from
[the API design](../backend/API_DESIGN.md); they are not a finalized DynamoDB
schema or database implementation.

```mermaid
erDiagram
    USER ||--o{ PARTICIPANT : joins
    USER ||--o{ EVENT : organizes
    EVENT ||--o{ PARTICIPANT : has
    PARTICIPANT ||--|| RESTRICTIONS : submits
    PARTICIPANT ||--|| PREFERENCES : submits
    PARTICIPANT ||--|| WISHLIST : owns
    EVENT ||--o{ DRAW_VERSION : versions
    DRAW_VERSION ||--o{ ASSIGNMENT : contains
    EVENT ||--o{ AUDIT_EVENT : records
    PARTICIPANT ||--o{ ASSIGNMENT : giver
    PARTICIPANT ||--o{ ASSIGNMENT : recipient

    USER {
        string user_id
        string display_name
    }
    EVENT {
        string event_id
        string organizer_id
        string status
        int current_draw_version
    }
    PARTICIPANT {
        string participant_id
        string event_id
        string user_id
        string status
    }
    RESTRICTIONS {
        string participant_id
        list forbidden_giver_ids
        list forbidden_recipient_ids
    }
    PREFERENCES {
        string participant_id
        list preferred_giver_ids
    }
    WISHLIST {
        string participant_id
        json items
    }
    DRAW_VERSION {
        string event_id
        int version
        string status
    }
    ASSIGNMENT {
        string event_id
        int version
        string giver_id
        string recipient_id
    }
    AUDIT_EVENT {
        string event_id
        string action
        datetime created_at
    }
```

Any database design must be derived from access patterns and privacy rules.
Sensitive assignment rows need access controls; an organizer-facing event query
must not expose them. Draw creation and recovery need atomic version changes,
and revealed history must not be overwritten.

## Authentication, authorization, and versions (proposed)

The API design proposes Cognito bearer JWT authentication. The service maps the
token subject to an internal user and participant. Self-service restriction,
preference, wishlist, withdrawal, and assignment operations must authorize
against that mapping. Organizer actions allow event administration but do not
grant assignment access. `/assignments/me` resolves the caller's giver row; it
does not accept an arbitrary giver ID.

Draw writes use expected-version checks. Only the latest eligible draw may be
revealed, and normal retrieval reads only the latest revealed version. A
withdrawal after reveal creates a newer version without erasing the fact that
the prior version was revealed. These are documented rules, not implemented
access controls.

## Validation and errors

Today, invalid matching inputs and impossible draws raise `MatchingError`; the
validator checks returned mappings independently. The proposed API maps
validation errors to structured HTTP responses and matching impossibility to
`422`, without leaking assignment pairs. Persistence failures must not publish
partial draws. Authentication, event-state checks, version conflicts, and
authorization do not exist in the current code.

## Proposed AWS direction

The project has discussed React, FastAPI, Amplify, Cognito, API Gateway, Lambda,
and DynamoDB. The API design proposes Cognito JWTs and routes/service boundaries.
Amplify hosting, API Gateway, Lambda, and DynamoDB remain candidate deployment
components only: none is configured, deployed, or integrated in this repository.
