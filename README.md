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

The backend is a local-development FastAPI application. Events, Participants,
Draws, Wishlists, and Preferences/Restrictions can use in-memory or DynamoDB
repositories selected through environment configuration. These features are implemented:

- Event creation and retrieval.
- Participant join, event roster listing, and withdrawal.
- Private wishlist submission/retrieval, including safely encoded Amazon India
  search links. Links are search shortcuts; no product information is fetched.
- Preferred givers, forbidden givers, and forbidden recipients.
- Hard-constraint validation, perfect matching, soft preference scoring, and
  independent assignment validation.
- Draw generation, organizer reveal, and retrieval of the requesting
  participant's assignment only.
- Withdrawal before a draw, after an unrevealed draw, and after a revealed draw.
  Post-draw recovery creates a new version, retains the prior draw record, and
  returns change and notification-candidate IDs without assignment pairs.

| Area | Status | Current technology or limitation |
|---|---|---|
| Matching and recovery | Implemented | Python; Hungarian maximum-weight matching and independent validation |
| HTTP API | Implemented for the features above | FastAPI and Pydantic |
| Tests | Implemented | Pytest: matching, recovery, and API tests |
| Storage | Partial persistence | Events, Participants, Draws, Wishlists, and Settings support in-memory or DynamoDB |
| Authentication | Backend integration implemented; AWS setup blocked | Cognito phone OTP/email verification APIs and RS256 JWT validation exist. Protected routes use verified `sub`; no User Pool is provisioned because an AWS Organizations SCP blocks SMS account inspection. |
| Notifications | Not implemented | Recovery returns candidate participant IDs only |
| Frontend | Not present | React was discussed as a future option, not implemented |
| Cloud deployment | Not configured | DynamoDB Local is supported; the Core table is deployed in `ap-south-1`; Cognito pool provisioning is blocked pending SMS permissions, and Lambda, API Gateway, EventBridge, and Amplify remain future work |

The auth API requires `COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID`, and
`AWS_REGION` after a pool is provisioned. The app client must allow
`ALLOW_USER_AUTH`; the pool must use the Essentials plan with SMS OTP enabled.
Do not treat the auth flows as live until AWS SMS sandbox, send permissions,
India routing, and OTP delivery are verified. Read the [API design](backend/API_DESIGN.md)
for endpoint contracts and the [roadmap](docs/ROADMAP.md) for the blocker.

The in-memory recovery flow uses in-process coordination and rollback. It does
not provide durable transactions or multi-worker guarantees. Previously
revealed assignments cannot be made secret again, even when recovery creates a
new current draw.

## Architecture

```text
Client (no frontend implemented)
          | HTTP / JSON
          v
FastAPI routes -> services -> selected in-memory or DynamoDB repositories
                       |
                       v
              matching and recovery package
```

Routes handle HTTP and response models; services enforce event and participant
rules and coordinate repositories; the matching package remains independent of
FastAPI and storage. The frontend must never generate assignments. For the
current API contract, see [Backend API design](backend/API_DESIGN.md).

## Technology stack

| Component | Current | Planned / proposed |
|---|---|---|
| Backend | Python, FastAPI, Pydantic | Continue local-first development |
| Matching | Python package, Hungarian weighted matching | Performance evaluation as scale requirements become known |
| Frontend | None | React is a proposed option |
| Database | DynamoDB adapters for Events/Participants/Draws/Wishlists/Settings; memory by default | DynamoDB Local supported; AWS DynamoDB can be configured |
| Authentication | Cognito access-token `sub` on protected APIs | Backend flows/verifier implemented; AWS pool is not provisioned because SMS account checks are denied |
| Hosting / API | Local Uvicorn server | Amplify, API Gateway, and Lambda are proposed, not deployed |

## Repository layout

```text
.
├── README.md
├── docs/
│   ├── PROJECT_OVERVIEW.md
│   ├── ROADMAP.md
│   └── SYSTEM_ARCHITECTURE.md
└── backend/
    ├── API_DESIGN.md
    ├── requirements.txt
    ├── app/
    │   ├── api/              # Routes and dependency wiring
    │   ├── core/             # Environment-backed application settings
    │   ├── matching/         # Constraints, matching, scoring, validation, recovery
    │   ├── repositories/     # Memory stores plus Event/Participant DynamoDB adapters
    │   ├── schemas/          # Pydantic request and response models
    │   ├── services/         # Event, participant, wishlist, settings, draw workflows
    │   └── main.py           # FastAPI application
    └── tests/                # Matching, recovery, and API tests
```

## Setup and run locally

Use Python 3.11 or newer. From the repository root, in PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the API from `backend/`:

```powershell
uvicorn app.main:app --reload
```

The health check is at `http://127.0.0.1:8000/health`; interactive Swagger UI
is at `http://127.0.0.1:8000/docs`.

### Use DynamoDB Local

Docker Compose runs DynamoDB Local on port `8001` (the API uses `8000`). From
`backend/` in PowerShell:

```powershell
docker compose -f docker-compose.dynamodb.yml up -d
$env:STORAGE_BACKEND = "dynamodb"
$env:DYNAMODB_ENDPOINT_URL = "http://127.0.0.1:8001"
$env:DYNAMODB_TABLE_NAME = "SantaBridgeCore"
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

Table data is held in a named Docker volume. The AWS table `SantaBridgeCore`
has also been provisioned in `ap-south-1` for this project. To connect to it,
run from `backend/` in PowerShell:

```powershell
$env:STORAGE_BACKEND = "dynamodb"
$env:AWS_PROFILE = "your-aws-profile-name"
$env:AWS_REGION = "ap-south-1"
$env:DYNAMODB_TABLE_NAME = "SantaBridgeCore"
Remove-Item Env:DYNAMODB_ENDPOINT_URL -ErrorAction SilentlyContinue
uvicorn app.main:app --reload
```

Replace `your-aws-profile-name` with a profile listed by `aws configure list-profiles`. The backend uses the AWS CLI profile credential chain; do not copy access keys
into source code. Install requirements to include `botocore[crt]`, which supports
the AWS CLI login credential provider. Live Event/Participant/Draw/recovery,
Wishlist, and Preferences/Restrictions repository verification has passed. To
repeat it and clean up temporary records, run
`python scripts/verify_aws_dynamodb.py`.

Events, Participants, Draws, Wishlists, Preferences, and Restrictions use
DynamoDB in this milestone. The complete test suite uses Moto and does not
access an AWS account. Run it from `backend/`:

```powershell
python -m pytest -q
```

The default local organizer identity is `local-organizer`; it can be changed
with `APP_DEV_ORGANIZER_ID`. `STORAGE_BACKEND` defaults to `memory`; DynamoDB
mode uses the environment variables shown above. Protected API routes now
require a Cognito access token and use its verified `sub`; no live pool is
available yet, so set the Cognito environment variables only after AWS setup is
unblocked. Legacy optional `user_id` fields are ignored as identity inputs. Do
not expose this setup as a shared or production service. With the default
`memory` backend all data clears when the server restarts. With
`STORAGE_BACKEND=dynamodb`, Events, Participants, draw versions, assignment
rows, reveal state, recovery metadata, wishlists, preferences, and restrictions persist in the configured Core table.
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

## Contributing

Before changing code, read the overview, architecture, roadmap, and API design.
Keep matching and recovery logic independent from HTTP and storage. Preserve
hard restrictions and participant-level assignment privacy. Add or update tests
for behavior changes and run the complete Pytest suite from `backend/`. Clearly
label planned behavior and document assumptions or limitations.
