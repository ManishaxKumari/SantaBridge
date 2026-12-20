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
| Authentication | Integrated; live browser E2E pending | React uses Cognito managed login with email/password through OIDC authorization code + PKCE. Signup, email verification, and password recovery are handled by Cognito. FastAPI validates access-token signatures and derives identity from verified `sub`. Backend SMS authentication endpoints are disabled. |
| Notifications | Not implemented | Recovery returns candidate participant IDs only |
| Frontend | Implemented | React/Vite event UI; Cognito login and bearer-token API calls are wired |
| Cloud deployment | Not configured | Cognito pool and Core DynamoDB table exist in `ap-south-1`; Lambda, API Gateway, EventBridge, and Amplify deployment remain future work |

The frontend settings are in `frontend/.env.example`; copy it to
`frontend/.env.local`. Set `COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID`, and
`AWS_REGION` in the backend terminal before starting FastAPI. Cognito managed
login handles email/password sign-in, registration, email verification, and
password recovery; FastAPI accepts only verified access tokens. The pool is
configured with password as its only first-auth factor, email-only verification,
and email-only account recovery. A complete browser-to-live-token E2E through
this app remains to be run. See the [API design](backend/API_DESIGN.md)
and [roadmap](docs/ROADMAP.md).

Development events created with hand-entered IDs are not automatically linked
to Cognito subjects; use a migration or recreate test events before relying on
those old records with authenticated accounts.

The in-memory recovery flow uses in-process coordination and rollback. It does
not provide durable transactions or multi-worker guarantees. Previously
revealed assignments cannot be made secret again, even when recovery creates a
new current draw.

## Architecture

```text
React SPA (Cognito OIDC authorization code + PKCE)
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
| Frontend | React 19, Vite, Cognito OIDC login | Static hosting and Amplify deployment |
| Database | DynamoDB adapters for Events/Participants/Draws/Wishlists/Settings; memory by default | DynamoDB Local supported; AWS DynamoDB can be configured |
| Authentication | Cognito managed login, email/password, OIDC code + PKCE; FastAPI access-token verification | Live browser-to-API E2E and production session policies need further validation |
| Hosting / API | Local Uvicorn server | Amplify, API Gateway, and Lambda are proposed, not deployed |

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

Open `http://localhost:5173/`, choose **Sign in**, and use the email/password
form on Cognito's hosted page. Signup, email verification, and forgot-password
are available there. The SPA exchanges the code with PKCE and sends the
access token to FastAPI. The app client must allow the localhost callback and
logout URL. After sign-in, the footer confirms whether FastAPI verified the
session through `GET /api/v1/auth/me`. Never paste verification codes or tokens into chat or
logs.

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
- [Deployment](docs/DEPLOYMENT.md) — Lambda + API Gateway (SAM), Amplify
  Hosting, Cognito callback URLs and CORS.

## Contributing

Before changing code, read the overview, architecture, roadmap, and API design.
Keep matching and recovery logic independent from HTTP and storage. Preserve
hard restrictions and participant-level assignment privacy. Add or update tests
for behavior changes and run the complete Pytest suite from `backend/`. Clearly
label planned behavior and document assumptions or limitations.
