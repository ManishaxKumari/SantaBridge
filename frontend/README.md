# Secret Santa, Sorted: frontend

Two parts:

- `/`: a scroll-driven 3D landing page. A single snow-globe scene is pinned
  behind the page, and scrolling moves the camera and objects through eight
  chapters (hero + I–VII).
- Everything else: the event app, which talks to the FastAPI backend in `../backend`.

## Run

Start the backend first (from `../backend`, port 8000):

```bash
uvicorn app.main:app --port 8000
```

Then the frontend:

```bash
npm install
npm run dev      # http://localhost:5173, proxies /api to 127.0.0.1:8000
npm run build
```

## Stack

React 19 · Vite · three.js + React Three Fiber + drei · GSAP ScrollTrigger · Lenis · Framer Motion

## How the parallax works

- `src/scroll.js`: Lenis smooth scroll feeds a GSAP ScrollTrigger on the tall
  `#track` element. It exposes `scroll.k` (0 → 7, chapter position).
- `three/Experience.jsx` (`Rig`) damps `k` into `scroll.ks` for inertia. Each
  frame it interpolates the camera between per-chapter keyframes (`CAM`, plus
  `CAM_NARROW` for screens under 900px). It also adds pointer parallax and
  measures scroll speed (`scroll.shake`) so the snow inside the globe swirls
  when you scroll fast.
- Every 3D object reads `scroll.ks` in `useFrame` and drives its own timeline
  with `seg(k, a, b)` windows. No React re-renders happen per frame.
- `ui/Overlay.jsx` fades and drifts the chapter copy on the GSAP ticker.
  Framer Motion reveals headings word by word when a chapter becomes active.
- The "MERRY CHRISTMAS" title sits *behind* the transparent canvas, so the
  globe overlaps it as in the reference design.

| Chapter | Scene | File |
|---|---|---|
| 0 Hero | Snow globe under the title | `three/SnowGlobe.jsx` |
| I | Camera approaches the globe | `Experience.jsx` (`CAM`) |
| II | Camera passes through the glass into the miniature world | `Experience.jsx` |
| III | Gifts and ornaments float at different depths | `three/FloatingGifts.jsx`, `three/MatchGraph.jsx` |
| IV | Ornaments become participant nodes; gold arcs draw a valid draw; red pulse = forbidden pair | `three/MatchGraph.jsx` |
| V | Kabir withdraws; only Rahul's arc re-routes (6/7 preserved) | `three/MatchGraph.jsx` |
| VI | Giant present unwraps to reveal the invite | `three/GiantPresent.jsx` |
| VII | Back to the globe; a small gift opens inside it | `three/SnowGlobe.jsx` (`RevealGift`) |

All 3D models are built from code, and lighting comes from procedural
Lightformers. Nothing is downloaded at runtime except Google Fonts.

## App screens

| Route | What it does |
| --- | --- |
| `/login` | Pick or add the person you're acting as |
| `/create` | Create an exchange (name, budget, deadlines); you join as organizer |
| `/join`, `/join/:eventId` | Enter a code or open an invite link and join |
| `/events` | Your exchanges |
| `/events/:eventId` | Dashboard: wishlist, private preferences and restrictions, draw and reveal (organizer), unwrap your assignment, drop out with minimum-change recovery |

Code lives in `src/app` (API client, identity, shell, shared UI, dashboard
panels in `src/app/event`) and `src/pages`.

## Known limits (development preview)

- **Identity is not secure.** People are stored in this browser's
  localStorage, and the backend trusts the `user_id` the client sends. The
  profile switcher exists to demo several people from one browser. Cognito
  must replace this before anything is public.
- **Data is in memory.** Restarting the backend wipes every event.
- **No "recipient's wishlist" view.** The backend has no endpoint that lets a
  giver read their recipient's wishlist, so the assignment card shows only a
  name and the budget.
- **Hosting:** the app uses client-side routes, so Amplify (or any static host)
  needs a rewrite of unknown paths to `/index.html`.
