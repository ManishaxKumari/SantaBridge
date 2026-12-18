# SantaBridge

**Connecting your friends this Christmas Eve.**

SantaBridge is a privacy-first Secret Santa project for groups whose members
may live in different places. Ordinary randomizers can fail when people have
restrictions, or leave after assignments are made. This project adds
constraint-aware matching, soft preference optimization, and recovery after a
withdrawal.

## What exists today

The repository currently implements a Python matching package with hard
restrictions, preference-aware matching, independent assignment validation,
and three withdrawal workflows. A small FastAPI application also provides
health checks and basic event creation/retrieval. Event storage is temporary
and in memory. The project does not yet have a frontend, authentication,
durable persistence, notifications, or deployment configuration.

| Area | Current status | Technology / direction |
|---|---|---|
| Matching engine | Implemented | Python, pure functions |
| Backend API | `/health`, event management, and participant join/list/pre-draw withdrawal implemented | FastAPI |
| Request models | Health, event, and participant schemas implemented; remaining business models planned | Pydantic |
| Frontend | Not present | React and responsive UI planned |
| Storage | Temporary in-memory event repository; data is lost on process restart | DynamoDB is a proposed AWS target; schema undecided |
| Authentication | Not present; event routes use a temporary local organizer identity | Amazon Cognito is a proposed target |
| Cloud | Not configured | Amplify, API Gateway, Lambda, and DynamoDB are proposed |
| Tests | Matching, recovery, health, and event API tests present | Pytest |

## Why this project

A basic random draw cannot account for forbidden giver-recipient pairs, optimize
preferred givers, or safely recover when someone leaves after a reveal. SantaBridge
models the draw as a one-to-one matching problem: hard rules always determine
which edges are allowed, while soft preferences only score allowed edges.
After a revealed draw, recovery maximizes the number of still-valid old
assignments that can remain.

## Architecture at a glance

```text
Planned participant UI
        │ HTTP / JSON
        ▼
Planned FastAPI routes ── auth and request validation
        ▼
Planned service layer ─── state, ownership, versions, persistence
        ▼
Implemented Python matching package
        ▼
Planned persistence adapter / database
```

Assignment generation belongs on the backend. A future participant endpoint
must return only the authenticated participant's assignment; organizers do
not automatically see everyone else's assignments.

## Repository structure

```text
.
├── README.md
├── docs/
│   ├── PROJECT_OVERVIEW.md
│   ├── ROADMAP.md
│   └── SYSTEM_ARCHITECTURE.md
└── backend/
    ├── API_DESIGN.md
    ├── app/
    │   ├── api/
    │   │   ├── dependencies.py
    │   │   └── routes/
    │   │       ├── events.py
    │   │       ├── health.py
    │   │       └── participants.py
    │   ├── core/config.py
    │   ├── main.py
    │   ├── repositories/
    │   │   ├── event_repository.py
    │   │   └── participant_repository.py
    │   ├── schemas/
    │   │   ├── events.py
    │   │   ├── health.py
    │   │   └── participants.py
    │   ├── services/
    │   │   ├── event_service.py
    │   │   └── participant_service.py
    │   └── matching/
    │       ├── __init__.py
    │       ├── constraints.py
    │       ├── graph_builder.py
    │       ├── matcher.py
    │       ├── preference_scorer.py
    │       ├── recovery.py
    │       └── validator.py
    ├── requirements.txt
    └── tests/
        ├── test_events_api.py
        ├── test_health.py
        ├── test_matching.py
        └── test_recovery.py
```

## Setup and tests

Use Python 3.11 or newer. From the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

Run one module with `python -m pytest tests\test_matching.py -q` or
`python -m pytest tests\test_recovery.py -q`, while `backend/` is the working
directory so Python can import the `app` package.

Start the local development server from `backend/` with
`uvicorn app.main:app --reload`. The health endpoint is available at
`http://127.0.0.1:8000/health`; Swagger UI is at `http://127.0.0.1:8000/docs`.
Event data currently exists only in process memory and disappears when the
server restarts. Authentication is not implemented: event creation uses the
temporary organizer ID from `APP_DEV_ORGANIZER_ID` (default
`local-organizer`). Do not use this setup in a deployed or shared environment.
Participant join, roster-list, and before-draw withdrawal endpoints are
implemented. The development API accepts a client-supplied `user_id`; this is
not authentication and must be replaced by identity derived from verified auth
context. Post-draw withdrawal is rejected until assignment persistence and
service orchestration can safely invoke recovery.

## Developer documentation

- [Project overview](docs/PROJECT_OVERVIEW.md) — vision, user journey, and
  functional rules.
- [System architecture](docs/SYSTEM_ARCHITECTURE.md) — implemented matching
  design and proposed application architecture.
- [Development roadmap](docs/ROADMAP.md) — phase status, evidence,
  dependencies, and next work.
- [Backend API design](backend/API_DESIGN.md) — proposed routes, schemas,
  authorization, and service integration.

## Contributing

Before changing code, read the overview, architecture, roadmap, and API design.
Keep matching algorithms independent of HTTP and storage. Preserve the hard
constraints, assignment privacy, and current API design decisions unless the
team explicitly revises them. Add or update tests for behavior changes and run
the complete Pytest suite from `backend/`. In reviews, distinguish working code
from proposed architecture and identify any new assumptions.
# SantaBridge
