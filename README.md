# SantaBridge

**Connecting your friends this Christmas Eve.**

SantaBridge is a privacy-minded Secret Santa application for groups whose
members may live in different places. It generates assignments that obey
participant restrictions, considers preferred givers, and can recover when a
participant withdraws after a draw.

## The problem and our approach

Ordinary random Secret Santa generators usually assume every giver-recipient
pair is acceptable. They can produce assignments that violate personal
restrictions, cannot explain when restrictions make a draw impossible, and may
leave organizers to manually repair a draw after someone withdraws.

SantaBridge represents eligible giver-recipient pairs as a bipartite graph.
Hard restrictions remove edges from that graph. A maximum-weight matching then
considers soft preferences without ever overriding hard restrictions. After a
revealed draw, recovery gives priority to keeping as many still-valid prior
assignments as possible, then considers soft preferences. Assignment retrieval
is participant-scoped; draw creation and reveal responses do not return the
complete assignment map.

## Current implementation

SantaBridge has a React/Vite frontend and a FastAPI backend. The API can run
locally with Uvicorn and is deployed to AWS Lambda behind API Gateway. Events,
Participants, Draws, Wishlists, and Preferences/Restrictions use in-memory or
DynamoDB repositories selected through environment configuration. These features are implemented:

- Event creation and retrieval.
- Participant join, event roster listing, and withdrawal.
- Private flexible wishlists: a title is sufficient; details, price estimate,
  preferred maximum, and a specific Amazon.in product URL are optional. Search
  links cap results at the event budget. Product catalog data is not fetched or
  fabricated; eligible Amazon Creators API access is not configured.
- Preferred givers, forbidden givers, and forbidden recipients.
- Hard-constraint validation, perfect matching, soft preference scoring, and
  independent assignment validation.
- Draw generation, organizer reveal, and retrieval of the requesting
  participant's assignment only.
- Withdrawal before a draw, after an unrevealed draw, and after a revealed draw.
  Post-draw recovery creates a new version, retains the prior draw record, and
  returns change and notification-candidate IDs without assignment pairs.
- Branded Cognito email/password account screens, email verification, and
  password recovery, while keeping the existing OAuth authorization-code +
  PKCE path.
- Mandatory name/mobile profile onboarding, private saved-address management,
  event-specific phone/address consent, consented member contact, and
  post-reveal delivery address access for the current giver.

| Area | Status | Current technology or limitation |
|---|---|---|
| Matching and recovery | Implemented | Python; Hungarian maximum-weight matching and independent validation |
| HTTP API | Implemented for the features above | FastAPI and Pydantic |
| Tests | Implemented | Pytest: matching, recovery, and API tests |
| Storage | Partial persistence | Core event data uses SantaBridgeCore; profile, addresses, and event consent use SantaBridgePrivate. Both have in-memory test adapters. |
| Authentication | Integrated; live browser E2E pending | Cognito SRP/email screens plus OIDC code + PKCE fallback; FastAPI validates access JWTs and profile routes verify the ID token. No SMS auth. |
| Notifications | Not implemented | Recovery returns candidate participant IDs only |
| Frontend | Implemented; browser QA pending | React/Vite event, auth, onboarding, address, and event privacy screens call real APIs |
| Cloud deployment | Deployed, with an AWS policy blocker | Amplify serves the React SPA; API Gateway and Lambda serve FastAPI; existing Cognito and DynamoDB resources are reused. An AWS Organizations policy currently denies DynamoDB `ConditionCheckItem`, so invitation-join and private-consent transactions that use condition checks can still fail. |

The frontend settings are in `frontend/.env.example`; copy it to
`frontend/.env.local`. Set `COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID`, and
`AWS_REGION` in the backend terminal before starting FastAPI. The branded
frontend uses Cognito SRP for email/password sign-in and Cognito email flows for
registration, confirmation, and password recovery; it never sends passwords to
FastAPI. The pool is
configured with password as its only first-auth factor, email-only verification,
and email-only account recovery. A complete live browser-to-API journey remains
to be run. See the [API design](backend/API_DESIGN.md)
and [roadmap](docs/ROADMAP.md).

Development events created with hand-entered IDs are not automatically linked
to Cognito subjects; use a migration or recreate test events before relying on
those old records with authenticated accounts.

The in-memory recovery flow uses in-process coordination and rollback. It does
not provide durable transactions or multi-worker guarantees. Previously
revealed assignments cannot be made secret again, even when recovery creates a
new current draw.

## Architecture

The browser owns the user experience and calls the backend over HTTPS. Cognito
handles sign-in; FastAPI verifies the access token and derives user identity
from its trusted `sub` claim. Business rules and matching stay on the backend.

```mermaid
flowchart LR
  Person[Participant or organizer] --> SPA[React and Vite SPA on Amplify]
  SPA -->|Email and password or OAuth PKCE| Cognito[Amazon Cognito]
  Cognito -->|Access token| SPA
  SPA -->|HTTPS with bearer token| Gateway[API Gateway HTTP API]
  Gateway --> Lambda[AWS Lambda with Mangum]
  Lambda --> FastAPI[FastAPI routes and Pydantic schemas]
  FastAPI --> Services[Application services]
  Services --> Matching[Matching and recovery package]
  Services --> Repositories[Repository adapters]
  Repositories --> Core[(SantaBridgeCore)]
  Repositories --> Private[(SantaBridgePrivate)]
  Scheduler[EventBridge Scheduler] --> Deadline[Deadline Lambda]
  Deadline --> Core
```

### How a request moves

1. The React app collects event, wishlist, preference, or privacy input and
   sends it to API Gateway with the Cognito access token.
2. FastAPI routes validate request shapes with Pydantic. Authentication checks
   the token and supplies the Cognito `sub`; services enforce membership,
   organizer, consent, and event-state rules.
3. Services call repository interfaces. The configured adapter uses memory for
   lightweight development/tests or DynamoDB for persistent operation.
4. For a draw, the draw service loads active participants and their settings,
   calls the independent matching package, validates its result, then stores
   and publishes a new version. The browser never computes assignments.
5. Assignment retrieval returns only the signed-in participant's recipient.
   Recovery creates a newer version and retains prior draw history; its metadata
   contains affected participant IDs, not assignment pairs or recipient names.

This sequence shows the draw path. Other requests follow the same API, service,
and repository layers; they call the matching engine only when needed.

```mermaid
sequenceDiagram
  actor User
  participant SPA as React SPA
  participant Cognito
  participant API as API Gateway and FastAPI
  participant Service as Draw service
  participant Repo as Repository adapter
  participant DB as Core or Private table
  participant Match as Matching package
  User->>SPA: Start a draw
  SPA->>Cognito: Sign in or refresh session
  Cognito-->>SPA: Access token
  SPA->>API: Draw request plus bearer token
  API->>Service: Validate identity and request
  Service->>Repo: Load event, active members, and settings
  Repo->>DB: Read event data
  DB-->>Repo: Event data
  Repo-->>Service: Matching inputs
  Service->>Match: Find and validate assignment
  Match-->>Service: Valid assignment
  Service->>Repo: Save and publish draw version
  Repo->>DB: Persist draw and assignment rows
  DB-->>Repo: Commit result
  Service-->>API: Draw status and version only
  API-->>SPA: Response without the assignment map
```

### Component responsibilities

| Part | Responsibility |
|---|---|
| React SPA | Screens and user input; no assignment generation or private-data authorization decisions |
| Cognito | Email/password registration and verification, password recovery, and OAuth PKCE sign-in |
| API Gateway and Lambda | Public HTTPS entry point and FastAPI runtime adapter |
| FastAPI routes and schemas | HTTP contracts, request validation, and structured responses |
| Services | Business rules, authorization, repository coordination, and matching orchestration |
| Matching package | Candidate edges, hard restrictions, soft preference scoring, perfect matching, validation, and minimum-change recovery |
| SantaBridgeCore | Events, memberships, invitations, wishlists, preferences/restrictions, draw versions, and assignments |
| SantaBridgePrivate | Profiles, saved addresses, and event-specific phone/address consent |
| EventBridge Scheduler and deadline Lambda | Idempotent processing of configured event deadline milestones |

Core and Private are separate privacy boundaries. General event and participant
responses do not contain private contact or address data. A shared phone number
is available only to authorized active event members. A delivery address is
available only to the current assigned giver after reveal and while consent,
address version, and membership remain valid. Organizers do not bypass these
rules.

**Current deployment limitation:** the Lambda role has `ConditionCheckItem`
scoped to both tables, but an AWS Organizations policy denies that action.
Invitation-join and private-consent transactions that use condition checks can
therefore still fail. The organization policy must be amended by its
administrator before those live flows can be verified reliably.

For route-level request and response details, see
[Backend API design](backend/API_DESIGN.md). For the wider current/proposed
architecture, see [System architecture](docs/SYSTEM_ARCHITECTURE.md).

## Technology stack

| Component | Current | Planned / proposed |
|---|---|---|
| Backend | Python, FastAPI, Pydantic | Continue local-first development |
| Matching | Python package, Hungarian weighted matching | Performance evaluation as scale requirements become known |
| Frontend | React 19, Vite, Cognito SRP email/password screens and OIDC PKCE fallback | Visual/browser QA continues |
| Database | SantaBridgeCore and SantaBridgePrivate adapters for implemented domains; memory by default | DynamoDB Local supported; IAM/KMS hardening remains |
| Authentication | Cognito email/password SRP and email verification/reset, OIDC code + PKCE, FastAPI JWT verification | Live browser-to-API E2E and production session policies need further validation |
| Hosting / API | Amplify, API Gateway HTTP API, Lambda, and local Uvicorn | Stack is deployed; some transactional flows are blocked by the organization policy described above |

## Repository layout

```text
.
├── README.md
├── docs/                    # Project overview, architecture, and roadmap
├── frontend/                # React/Vite SPA with Cognito OIDC sign-in
│   ├── .env.example          # Public Cognito/API configuration template
│   └── src/
└── backend/
    ├── API_DESIGN.md
    ├── requirements.txt
    ├── app/                  # FastAPI routes, services, schemas, matching, repositories
    └── tests/                # Matching, recovery, authentication, and API tests
```

## Setup and run locally

Use Python 3.11 or newer. From the repository root, in PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Start the API from `backend/`:

```powershell
uvicorn app.main:app --reload
```

The health check is at `http://127.0.0.1:8000/health`; interactive Swagger UI
is at `http://127.0.0.1:8000/docs`.

### Run the React app with Cognito

In the backend PowerShell terminal, configure the existing pool and start the
API:

```powershell
$env:COGNITO_USER_POOL_ID = "ap-south-1_Iba53vHv3"
$env:COGNITO_APP_CLIENT_ID = "6htvh13alk1fjbsdi0utrdf80r"
$env:AWS_REGION = "ap-south-1"
uvicorn app.main:app --reload
```

In a second terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:5173/` and choose **Create account** or **Sign in**.
The branded forms use Cognito SRP for passwords and Cognito email flows for
account verification and password recovery. Passwords and codes go to Cognito,
not FastAPI. Hosted OAuth authorization-code + PKCE remains available as a
fallback; the app client must allow the localhost callback and logout URLs.
After sign-in, first-time users complete name/mobile onboarding; mobile is
unverified. Saved addresses and event-specific phone/address consent are
available after onboarding. Never paste verification codes or tokens into chat
or logs.

### Use DynamoDB Local

Docker Compose runs DynamoDB Local on port `8001` (the API uses `8000`). From
`backend/` in PowerShell:

```powershell
docker compose -f docker-compose.dynamodb.yml up -d
$env:STORAGE_BACKEND = "dynamodb"
$env:DYNAMODB_ENDPOINT_URL = "http://127.0.0.1:8001"
$env:DYNAMODB_TABLE_NAME = "SantaBridgeCore"
$env:DYNAMODB_PRIVATE_TABLE_NAME = "SantaBridgePrivate"
$env:AWS_REGION = "ap-south-1"
# Dummy credentials required by the local emulator only; never use these in AWS.
$env:AWS_ACCESS_KEY_ID = "local"
$env:AWS_SECRET_ACCESS_KEY = "local"
python scripts/create_local_dynamodb_table.py
uvicorn app.main:app --reload
```

To stop the local service, run:

```powershell
docker compose -f docker-compose.dynamodb.yml stop
```

Table data is held in a named Docker volume. The local table script creates both
Core and Private. The AWS tables `SantaBridgeCore` and `SantaBridgePrivate`
have also been provisioned in `ap-south-1`. To connect to them,
run from `backend/` in PowerShell:

```powershell
$env:STORAGE_BACKEND = "dynamodb"
$env:AWS_PROFILE = "your-aws-profile-name"
$env:AWS_REGION = "ap-south-1"
$env:DYNAMODB_TABLE_NAME = "SantaBridgeCore"
$env:DYNAMODB_PRIVATE_TABLE_NAME = "SantaBridgePrivate"
Remove-Item Env:DYNAMODB_ENDPOINT_URL -ErrorAction SilentlyContinue
uvicorn app.main:app --reload
```

Replace `your-aws-profile-name` with a profile listed by `aws configure list-profiles`. The backend uses the AWS CLI profile credential chain; do not copy access keys
into source code. Install requirements to include `botocore[crt]`, which supports
the AWS CLI login credential provider. Live Core-table event, draw, wishlist,
and settings verification has passed. From `backend/`, run
`python scripts/verify_private_data_live.py` to verify profile, address, consent,
and authorized address reads using uniquely tagged temporary data. It cleans up
only rows created by that run and requires an AWS CLI profile with DynamoDB
access in `ap-south-1`.

Events, Participants, Draws, Wishlists, Preferences, and Restrictions use
SantaBridgeCore; Profiles, Addresses, and event privacy use SantaBridgePrivate.
The complete test suite uses Moto and does not
access an AWS account. Run it from `backend/`:

```powershell
python -m pytest -q
```

The default local organizer identity is `local-organizer`; it can be changed
with `APP_DEV_ORGANIZER_ID`. `STORAGE_BACKEND` defaults to `memory`; DynamoDB
mode uses the environment variables shown above. Protected API routes now
require a Cognito access token and use its verified `sub`; profile routes also
validate the ID token for verified email. Legacy optional `user_id` fields are
ignored as identity inputs. Do
not expose this setup as a shared or production service. With the default
`memory` backend all data clears when the server restarts. With
`STORAGE_BACKEND=dynamodb`, Events, Participants, draw versions, assignment
rows, reveal state, recovery metadata, wishlists, preferences, and restrictions
persist in Core. Profile, address, and event privacy records persist in the
configured Private table.
Draw assignments are staged and completeness-checked before a conditional
transaction publishes the new version. Recovery publication also atomically
updates participant status and event count. Wishlist and settings writes also
check the event and participant state transactionally. A draw stores the hard
restrictions and soft preferences used at generation so later recovery retains
those rules.

## Documentation

- [Project overview](docs/PROJECT_OVERVIEW.md) — motivation, user journey, and
  functional rules.
- [System architecture](docs/SYSTEM_ARCHITECTURE.md) — current implementation
  and proposed architecture.
- [Roadmap](docs/ROADMAP.md) — implementation status, evidence, and next work.
- [Backend API design](backend/API_DESIGN.md) — routes, request/response
  contracts, security rules, and service behavior.
- [Database design](DATABASE_DESIGN.md) - proposed DynamoDB entities, keys,
  access patterns, privacy rules, transaction strategy, and migration plan.
- [Deployment](docs/DEPLOYMENT.md) — Lambda + API Gateway (SAM), Amplify
  Hosting, Cognito callback URLs and CORS.

## Contributing

Before changing code, read the overview, architecture, roadmap, and API design.
Keep matching and recovery logic independent from HTTP and storage. Preserve
hard restrictions and participant-level assignment privacy. Add or update tests
for behavior changes and run the complete Pytest suite from `backend/`. Clearly
label planned behavior and document assumptions or limitations.
