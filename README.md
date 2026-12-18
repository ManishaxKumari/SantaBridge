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
and three withdrawal workflows. Its tests run with Pytest. The project does
not yet have an HTTP application, frontend, authentication, persistence,
notifications, or deployment configuration.

| Area | Current status | Technology / direction |
|---|---|---|
| Matching engine | Implemented | Python, pure functions |
| Backend API | Contract designed, not implemented | FastAPI planned |
| Request models | Sketched in API design, not implemented | Pydantic planned |
| Frontend | Not present | React and responsive UI planned |
| Database | Not present | DynamoDB is a proposed AWS target; schema undecided |
| Authentication | Not present | Amazon Cognito is a proposed target |
| Cloud | Not configured | Amplify, API Gateway, Lambda, and DynamoDB are proposed |
| Tests | Matching and recovery tests present | Pytest |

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
    │   ├── __init__.py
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

There is no application server to run yet. Although FastAPI and Uvicorn appear
in `backend/requirements.txt`, no FastAPI app or route module currently exists.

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
