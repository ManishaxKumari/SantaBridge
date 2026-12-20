# SantaBridge frontend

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

Copy `.env.example` to `.env.local` before starting Vite. It contains the
existing Cognito pool, public app client, issuer, region, and localhost callback
configuration. The app client must use authorization-code grant and allow
`http://localhost:5173/` as both callback and sign-out URL.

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
| `/login` | Redirect to Cognito managed login; email OTP is entered on Cognito's page |
| `/create` | Create an exchange (name, budget, deadlines); you join as organizer |
| `/join`, `/join#<code>` | Enter an invitation code or open an invite link, preview the event and join |
| `/join/:eventId` | Links from before invitation codes; explains that a new link is needed |
| `/events` | Your exchanges and your role in each (`GET /events/me`) |
| `/events/:eventId` | Dashboard: invite links (organizer: create, share, revoke), wishlist, private preferences and restrictions, draw and reveal (organizer), unwrap your assignment, drop out with minimum-change recovery |

Code lives in `src/app` (OIDC configuration, authenticated API client, identity
view, shell, shared UI, dashboard panels in `src/app/event`) and `src/pages`.

## Known limits (development preview)

- **Authentication is integrated but needs a full live browser check.** The
  SPA uses authorization code + PKCE, keeps OIDC user state in session storage,
  and sends the Cognito access token to FastAPI. The backend verifies signature,
  issuer, expiry, token use, and app client. Events and
  roles always come from the API and are not cached.
  Email OTP is handled by Cognito managed login. The backend's SMS OTP APIs
  remain available, but the frontend currently uses the hosted login page.
- **Invitation codes are shown once.** The API returns a code only when it is
  created and has no route to list invitations. The app holds codes in memory
  until the page reloads, and keeps only invitation IDs and expiry times in
  localStorage so the organizer can still revoke from the same browser. Codes
  travel in the URL fragment, which is never sent to the web host.
- **Local data is in memory** unless `STORAGE_BACKEND=dynamodb` is set for the
  backend; the deployed Lambda always uses DynamoDB.
- **Recipient's wishlist:** after the reveal, the gift card shows the wishlist
  of the one person you drew (`GET /events/{id}/assignments/me/wishlist`).
- Wishlist ideas require only a title; details, estimated price, preferred
  maximum, and a specific Amazon.in product URL are optional. Amazon search
  links include an event-budget price filter. Product catalog cards and images
  are unavailable until eligible Amazon Creators API credentials are configured;
  the app does not scrape or invent product data.
- **Hosting:** see [../docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md). The SPA needs the
  rewrite rule in `amplify-rewrites.json` so deep links load `/index.html`.
