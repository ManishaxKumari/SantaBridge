# Project Overview

## Vision and motivation

**SantaBridge — Connecting your friends this Christmas Eve.** SantaBridge is a
planned privacy-first Secret Santa service for friends organizing an exchange
across different locations. Its first engineering goal is reliable assignment
under hard restrictions, with preference optimization and safe recovery when a
participant withdraws.

Ordinary randomizers usually assume every giver can be paired with every other
participant. They can create forbidden pairs, have no explanation when rules
make a draw impossible, and often discard all previous assignments after a
late withdrawal. SantaBridge models assignment as a constrained one-to-one
matching problem instead.

## Objectives and users

Primary users are event organizers and participants. Organizers configure an
event and initiate a draw. Participants join, submit private restrictions,
preferences, and wishlists, view their own revealed assignment, and may withdraw.

The product objectives are:

- Produce a complete valid draw or report that no valid draw exists.
- Maximize soft preference satisfaction without violating hard restrictions.
- After a reveal, preserve as many still-valid previous assignments as possible.
- Keep each assignment private to its giver and protect participant data from
  unnecessary organizer access.

## Intended user journey

1. An organizer creates an event, sets budget and deadlines, and shares an
   invitation.
2. Participants join with the invitation.
3. Each participant submits hard restrictions and optional preferred givers.
4. Each participant submits a private wishlist.
5. The organizer initiates the draw.
6. A backend service calls the matching engine and stores a new draw version.
7. The organizer triggers reveal; each participant privately fetches only their
   own giver assignment and the assigned recipient's permitted wishlist.
8. If someone withdraws, the service selects the appropriate workflow based on
   whether there is no draw, an unrevealed draw, or a revealed draw.

Steps 1–8 describe the intended product. Only the matching and recovery logic
and their tests are implemented; there is not yet a user-facing application.

## Matching concepts

The matching package represents an edge as `giver → recipient`.

### Hard constraints

- No self-assignment.
- Every active participant gives exactly once.
- Every active participant receives exactly once.
- A forbidden directed giver-recipient edge is never selected.
- If no perfect matching exists under those rules, raise `MatchingError` rather
  than weaken the rules or return a partial assignment.

For example, if Priya does not want to receive from Rahul, the forbidden edge is
`Rahul → Priya`. If Priya does not want to give to Rahul, the forbidden edge is
`Priya → Rahul`.

### Soft preferences

Preferences use `receiver_id → [preferred_giver_ids]`. If Priya prefers Sourav,
the scored edge is `Sourav → Priya`. Each preferred eligible edge currently
receives score 1, and ordinary eligible edges score 0. The Hungarian maximum-
weight matching chooses a perfect matching with the highest total score.
Preferences cannot add an edge that self-assignment or a hard restriction
removed. Participants without preferences remain eligible for all other valid
edges.

### Withdrawal and recovery

The recovery API has three separate pure workflows:

- **Before draw:** remove withdrawn IDs from both giver and receiver sides and
  generate the first draw. There is no previous assignment objective.
- **After draw, before reveal:** supersede the unrevealed version and make a
  fresh draw for active participants. The previous draw is not optimized for
  preservation.
- **After reveal:** remove withdrawn participants and score each still-active,
  still-allowed old assignment as 1. The weighted matcher maximizes how many
  old giver assignments remain. A forbidden old edge is never preserved.

Normal rematching prioritizes a new valid draw (and, where provided, user soft
preferences). Minimum-change recovery prioritizes valid previous assignments.
Already revealed information cannot be made secret again.

## Privacy and system rules

- The browser must not generate assignment mappings.
- A future assignment API must derive the giver from the authenticated identity
  and return only that participant's assignment for the current revealed draw.
- Organizer privileges do not automatically include access to participant
  assignments, preferences, restrictions, or wishlists.
- Normal retrieval must not expose superseded draw versions.
- Recovery results contain a full assignment for trusted service code, plus
  separate metadata. API routes must serialize only safe metadata.
- Future notifications should be addressed by participant ID and must not name
  the new recipient.

## Implementation status

Implemented modules and algorithm details are described in the
[system architecture](SYSTEM_ARCHITECTURE.md). The proposed HTTP contract is in
[backend/API_DESIGN.md](../backend/API_DESIGN.md), and phase status is in the
[development roadmap](ROADMAP.md).
