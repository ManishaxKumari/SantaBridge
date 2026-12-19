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

The backend is a local-development FastAPI application. These features are
implemented:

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
| Storage | Temporary | Process-local in-memory repositories; data disappears on restart |
| Authentication | Development-only identity | Client-supplied `user_id` is forgeable; not production authorization |
| Notifications | Not implemented | Recovery returns candidate participant IDs only |
| Frontend | Not present | React was discussed as a future option, not implemented |
| Cloud deployment | Not configured | AWS services remain a proposed direction |

The in-memory recovery flow uses in-process coordination and rollback. It does
not provide durable transactions or multi-worker guarantees. Previously
revealed assignments cannot be made secret again, even when recovery creates a
new current draw.

## Architecture

```text
Client (no frontend implemented)
          | HTTP / JSON
          v
FastAPI routes -> services -> in-memory repositories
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
| Database | In-memory repositories | DynamoDB is a proposed AWS target; schema and access patterns are not finalized |
| Authentication | Temporary development `user_id` values | Cognito is a proposed option; identity must come from verified auth context |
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
    │   ├── repositories/     # In-memory data stores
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

Run the complete test suite from `backend/`:

```powershell
python -m pytest -q
```

The default local organizer identity is `local-organizer`; it can be changed
with `APP_DEV_ORGANIZER_ID`. Participant endpoints currently accept
client-supplied `user_id` values as a development convenience. Do not expose
this setup as a shared or production service. All repositories are in memory,
so restarting the server clears events, participants, settings, wishlists, and
draw history.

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
