import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import gsap from 'gsap'
import { useNavigate } from 'react-router-dom'
import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import BrandLogo from '../brand/BrandLogo.jsx'
import { scroll, scrollToChapter, CHAPTER_COUNT } from '../scroll.js'

const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
const seg = (x, a, b) => clamp((x - a) / (b - a))

export const CHAPTERS = [
  { n: '00', title: 'Merry Christmas' },
  { n: 'I', title: 'The Magic Begins' },
  { n: 'II', title: 'A World of Surprises' },
  { n: 'III', title: 'The Art of Giving' },
  { n: 'IV', title: 'The Perfect Match' },
  { n: 'V', title: 'When Plans Change' },
  { n: 'VI', title: 'Your Secret Surprise' },
  { n: 'VII', title: 'The Grand Reveal' },
]

/** Words rise out of a mask, staggered, whenever the chapter becomes active. */
function Reveal({ text, active, className, as: Tag = 'h2', delay = 0 }) {
  const words = text.split(' ')
  return (
    <Tag className={className}>
      <span className="sr-only">{text}</span>
      {words.map((w, i) => (
        <span className="mask" key={i} aria-hidden="true">
          <motion.span
            className="word"
            initial={false}
            animate={active ? { y: '0%', opacity: 1, rotate: 0 } : { y: '140%', opacity: 0, rotate: 4 }}
            transition={{ duration: 1.1, ease: [0.19, 1, 0.22, 1], delay: active ? delay + i * 0.07 : 0 }}
          >
            {w}
          </motion.span>
        </span>
      ))}
    </Tag>
  )
}

function Eyebrow({ i }) {
  return (
    <p className="eyebrow">
      <span className="eyebrow-num">{CHAPTERS[i].n}</span>
      <span className="eyebrow-rule" />
      {CHAPTERS[i].title}
    </p>
  )
}

const HERO_SPARKLES = [
  { x: 120, y: 102, s: 1.7, d: '0ms' },
  { x: 215, y: 74, s: 2.1, d: '70ms' },
  { x: 325, y: 58, s: 1.6, d: '150ms' },
  { x: 460, y: 50, s: 2.3, d: '30ms' },
  { x: 595, y: 58, s: 1.7, d: '130ms' },
  { x: 705, y: 74, s: 2.1, d: '85ms' },
  { x: 800, y: 102, s: 1.7, d: '175ms' },
  { x: 280, y: 98, s: 1.5, d: '210ms' },
  { x: 640, y: 98, s: 1.5, d: '110ms' },
  { x: 390, y: 88, s: 1.4, d: '55ms' },
  { x: 530, y: 88, s: 1.4, d: '195ms' },
]

function HeroBrandReveal() {
  return (
    <div className="hero-brand-reveal">
      <svg className="hero-reveal-svg" viewBox="0 0 920 160" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="hero-bridge-gold" x1="0" x2="1">
            <stop offset="0" stopColor="#b8894b" />
            <stop offset="0.5" stopColor="#fff0c9" />
            <stop offset="1" stopColor="#b8894b" />
          </linearGradient>
        </defs>

        <g className="hero-bridge">
          <path
            className="hero-bridge-arch"
            d="M 40 136 C 280 24, 640 24, 880 136"
            stroke="url(#hero-bridge-gold)"
            strokeWidth="3"
            strokeLinecap="round"
            pathLength="100"
          />
          <path
            className="hero-bridge-chord"
            d="M 64 136 C 292 42, 628 42, 856 136 M 164 98 L 164 123 M 278 68 L 278 96 M 460 52 L 460 82 M 642 68 L 642 96 M 756 98 L 756 123"
            stroke="rgba(216, 180, 119, 0.58)"
            strokeWidth="1.6"
            strokeLinecap="round"
            pathLength="100"
          />
        </g>

        <g className="hero-sleigh" fill="#f8e8c8">
          <g transform="translate(-52, -32) scale(1.9)">
            {/* Sleigh runner and body */}
            <path
              d="M 0 14 Q 10 19 22 14 M 3 13 L 18 13 L 21 8 L 15 8 L 12 4 L 3 5 Z"
              fill="#f8e8c8"
              stroke="#d8b477"
              strokeWidth="1.1"
              strokeLinejoin="round"
            />
            {/* Santa silhouette */}
            <path d="M 6 5 C 6 1, 10 0, 12 3 L 13 6 L 6 6 Z" fill="#f8e8c8" />
            <circle cx="9.5" cy="1.2" r="1.4" fill="#d8b477" />
            {/* Reins */}
            <path d="M 19 8 L 31 8" stroke="#d8b477" strokeWidth="0.9" strokeLinecap="round" />
            {/* Reindeer silhouette */}
            <path
              d="M 29 9 C 32 5, 37 5, 41 7 L 44 5 L 46 7 L 43 10 L 38 10 L 35 12 M 31 11 L 29 16 M 34 11 L 36 16 M 41 10 L 40 15 M 43 10 L 46 14"
              fill="none"
              stroke="#f8e8c8"
              strokeWidth="1.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            {/* Antlers */}
            <path
              d="M 43 5 L 42 1 M 42 3 L 40 2 M 44 5 L 46 1"
              fill="none"
              stroke="#d8b477"
              strokeWidth="1"
              strokeLinecap="round"
            />
          </g>
        </g>

        <g className="hero-sparkles">
          {HERO_SPARKLES.map((sp, i) => (
            <path
              key={i}
              className="hero-sparkle"
              style={{ animationDelay: sp.d, transformOrigin: `${sp.x}px ${sp.y}px` }}
              d={`M ${sp.x} ${sp.y - 6 * sp.s} L ${sp.x + 1.7 * sp.s} ${sp.y - 1.7 * sp.s} L ${sp.x + 6 * sp.s} ${sp.y} L ${sp.x + 1.7 * sp.s} ${sp.y + 1.7 * sp.s} L ${sp.x} ${sp.y + 6 * sp.s} L ${sp.x - 1.7 * sp.s} ${sp.y + 1.7 * sp.s} L ${sp.x - 6 * sp.s} ${sp.y} L ${sp.x - 1.7 * sp.s} ${sp.y - 1.7 * sp.s} Z`}
              fill="#ffe9ba"
            />
          ))}
        </g>
      </svg>

      <h1 className="hero-brand-wordmark">Secret Santa, Sorted!</h1>
    </div>
  )
}

function DiscoverButton() {
  return (
    <button className="discover" onClick={() => scrollToChapter(1)}>
      <span className="sr-only">Discover the magic: start the story</span>
      <svg viewBox="0 0 120 120" className="discover-ring" aria-hidden="true">
        <defs>
          <path id="circle" d="M60,60 m-46,0 a46,46 0 1,1 92,0 a46,46 0 1,1 -92,0" />
        </defs>
        <text>
          <textPath href="#circle" textLength="286" lengthAdjust="spacing">
            DISCOVER THE MAGIC ✶ DISCOVER THE MAGIC ✶
          </textPath>
        </text>
      </svg>
      <span className="discover-core" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="16" height="16">
          <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" />
        </svg>
      </span>
    </button>
  )
}

function Nav() {
  const navigate = useNavigate()
  return (
    <header className="nav">
      <a className="brand" href="#" aria-label="SantaBridge home" onClick={(e) => (e.preventDefault(), scrollToChapter(0))}>
        <BrandLogo variant="wordmark" />
      </a>
      <nav className="nav-links" aria-label="Story">
        <button onClick={() => scrollToChapter(3)}>How it works</button>
        <button onClick={() => scrollToChapter(4)}>Matching</button>
        <button onClick={() => scrollToChapter(5)}>Recovery</button>
        <button onClick={() => scrollToChapter(6)}>Join</button>
      </nav>
      <div className="nav-actions">
        <Link className="nav-signin" to="/login">
          Sign in
        </Link>
        <Link className="nav-signin nav-signup" to="/signup">
          Create account
        </Link>
        <button className="pill pill-small" onClick={() => navigate('/create', { viewTransition: true })}>
          Create event
        </button>
      </div>
    </header>
  )
}

function BridgeAnimation({ active }) {
  const reducedMotion = useReducedMotion()
  return (
    <svg className="bridge-animation" viewBox="0 0 360 128" aria-hidden="true">
      <defs>
        <linearGradient id="bridge-gold" x1="0" x2="1">
          <stop offset="0" stopColor="#b8894b" />
          <stop offset="0.5" stopColor="#fff0c9" />
          <stop offset="1" stopColor="#b8894b" />
        </linearGradient>
      </defs>
      <motion.path d="M 14 106 C 100 34 260 34 346 106" fill="none" stroke="url(#bridge-gold)" strokeWidth="3" strokeLinecap="round" initial={{ pathLength: 0, opacity: 0.45 }} animate={{ pathLength: active ? 1 : 0, opacity: active ? 1 : 0.45 }} transition={{ pathLength: { duration: 1.8, ease: [0.22, 1, 0.36, 1] }, opacity: { duration: 0.6 } }} />
      <motion.path d="M 22 107 C 108 42 252 42 338 107 M 40 95 L 40 107 M 76 71 L 76 86 M 112 56 L 112 72 M 148 48 L 148 63 M 184 46 L 184 61 M 220 48 L 220 63 M 256 56 L 256 72 M 292 71 L 292 86 M 328 95 L 328 107" fill="none" stroke="rgba(216,180,119,.52)" strokeWidth="1.2" strokeLinecap="round" initial={{ pathLength: 0, opacity: 0 }} animate={{ pathLength: active ? 1 : 0, opacity: active ? 0.8 : 0 }} transition={{ pathLength: { duration: 2, delay: 0.15, ease: 'easeOut' }, opacity: { duration: 0.5 } }} />
      <motion.g initial={{ opacity: 0, x: 22, y: 0 }} animate={active ? { opacity: 1, x: reducedMotion ? 166 : [22, 95, 166, 238, 310], y: reducedMotion ? -60 : [0, -46, -60, -46, 0] } : { opacity: 0, x: 22, y: 0 }} transition={active && !reducedMotion ? { opacity: { duration: 0.35 }, x: { duration: 3.8, ease: 'easeInOut', repeat: Infinity, repeatDelay: 1 }, y: { duration: 3.8, ease: 'easeInOut', repeat: Infinity, repeatDelay: 1 } } : { duration: 0.2 }}>
        <path d="M -12 0 C -9 -8 -2 -8 3 -3 L 9 -3 L 12 1 L 7 5 L -6 5 Z M -12 6 Q -2 11 10 6" fill="#f6e4c0" stroke="#d8b477" strokeWidth="1.2" />
        <path d="M 15 -1 C 18 -9 24 -10 28 -6 L 31 -2 L 28 1 L 21 0 L 17 3 Z M 25 -7 L 25 -13 L 28 -10 L 31 -14 L 30 -7" fill="none" stroke="#f6e4c0" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        <path d="M 34 -1 C 37 -8 42 -9 46 -6 L 49 -2 L 46 1 L 40 0 L 36 3 Z M 43 -7 L 43 -12 L 46 -9 L 49 -13 L 48 -7" fill="none" stroke="#f6e4c0" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="-2" cy="-8" r="2.3" fill="#d8b477" />
        <path d="M -18 5 Q -11 9 -5 7" fill="none" stroke="#f6e4c0" strokeWidth="1.2" strokeLinecap="round" />
      </motion.g>
    </svg>
  )
}

function ChapterDots({ active }) {
  return (
    <nav className="dots" aria-label="Chapters">
      <ol>
        {CHAPTERS.slice(1).map((c, idx) => {
          const i = idx + 1
          return (
            <li key={c.n}>
              <button
                className={i === active ? 'is-active' : ''}
                onClick={() => scrollToChapter(i)}
                aria-label={`Chapter ${c.n}: ${c.title}`}
                aria-current={i === active ? 'step' : undefined}
              >
                <span className="dot-label">{c.title}</span>
                <span className="dot-num">{c.n}</span>
                <span className="dot" />
              </button>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/**
 * Each chapter block fades/drifts with the damped scroll position.
 * center = chapter position where the copy is fully visible.
 */
const WINDOWS = [
  { c: 0, w: [0.12, 0.45] },
  { c: 1, w: [0.2, 0.45] },
  { c: 2, w: [0.2, 0.42] },
  { c: 3, w: [0.22, 0.46] },
  { c: 4, w: [0.22, 0.46] },
  { c: 5, w: [0.2, 0.42] },
  { c: 6.08, w: [0.14, 0.34] },
  { c: 7, w: [0.24, 0.5] },
]

export default function Overlay({ ready }) {
  const blocks = useRef([])
  const bar = useRef()
  const [active, setActive] = useState(0)

  useEffect(() => {
    let current = -1
    const tick = () => {
      const k = scroll.ks
      blocks.current.forEach((el, i) => {
        if (!el) return
        const { c, w } = WINDOWS[i]
        const d = k - c
        const o = i === 0 && d < 0 ? 1 : 1 - seg(Math.abs(d), w[0], w[1])
        el.style.opacity = String(o)
        el.style.transform = `translate3d(0, ${-d * 70}px, 0)`
        el.style.visibility = o < 0.01 ? 'hidden' : 'visible'
      })
      if (bar.current) bar.current.style.transform = `scaleX(${k / (CHAPTER_COUNT - 1)})`
      const a = Math.round(k)
      if (a !== current) {
        current = a
        setActive(a)
      }
    }
    gsap.ticker.add(tick)
    return () => gsap.ticker.remove(tick)
  }, [])

  const set = (i) => (el) => (blocks.current[i] = el)
  const on = (i) => ready && active === i

  return (
    <div className={`overlay ${ready ? 'is-ready' : ''}`}>
      <Nav />

      {/* 00 — Hero */}
      <section className="chapter hero" ref={set(0)} aria-label="Merry Christmas">
        <HeroBrandReveal />
        <div className="hero-left">
          <Reveal as="p" className="hero-copy" text="Bring your favourite people together." active={on(0)} delay={1.4} />
          <motion.p className="hero-tagline" initial={{ opacity: 0 }} animate={{ opacity: ready ? 1 : 0 }} transition={{ delay: 2.1, duration: 1 }}>
            Sharing happiness this Christmas Eve.
          </motion.p>
          <motion.p
            className="hero-meta"
            initial={{ opacity: 0 }}
            animate={{ opacity: ready ? 1 : 0 }}
            transition={{ delay: 2, duration: 1.2 }}
          >
            Thoughtful gifting · Effortless planning
          </motion.p>
        </div>
        <motion.div
          className="hero-right"
          initial={{ opacity: 0, scale: 0.8 }}
          animate={{ opacity: ready ? 1 : 0, scale: ready ? 1 : 0.8 }}
          transition={{ delay: 1.8, duration: 1.2, ease: [0.19, 1, 0.22, 1] }}
        >
          <DiscoverButton />
        </motion.div>
      </section>

      {/* I — The magic begins */}
      <section className="chapter ch-left ch-1" ref={set(1)}>
        <Eyebrow i={1} />
        <Reveal className="display" text="The magic begins" active={on(1)} />
        <p className="body">
          A little thought goes a long way. Bring friends together, set a budget, and make space for a more meaningful
          exchange.
        </p>
      </section>

      {/* II — A world of surprises */}
      <section className="chapter ch-bottom-left ch-2" ref={set(2)}>
        <Eyebrow i={2} />
        <Reveal className="display" text="A world of surprises" active={on(2)} />
        <p className="body">
          Some surprises are worth keeping. Share gift ideas and preferences, then let the best part unfold in its own time.
        </p>
      </section>

      {/* III — The art of giving */}
      <section className="chapter ch-right ch-3" ref={set(3)}>
        <Eyebrow i={3} />
        <Reveal className="display display-line" text="The art of giving" active={on(3)} />
        <ol className="steps">
          <li>
            <span className="step-n">01</span>
            <div>
              <h3>Create the event</h3>
              <p>Choose a budget and dates, then invite your favourite people.</p>
            </div>
          </li>
          <li>
            <span className="step-n">02</span>
            <div>
              <h3>Write a wishlist</h3>
              <p>Save a few ideas and browse for something they’ll love.</p>
            </div>
          </li>
          <li>
            <span className="step-n">03</span>
            <div>
              <h3>Shape the draw</h3>
              <p>Share your preferences and let everyone feel comfortable joining in.</p>
            </div>
          </li>
        </ol>
      </section>

      {/* IV — The perfect match */}
      <section className="chapter ch-left ch-4" ref={set(4)}>
        <Eyebrow i={4} />
        <Reveal className="display chapter-headline" text="A little magic. A perfect match." active={on(4)} />
        <p className="body">
          Everyone has someone to surprise, and someone to be surprised by. We take care of the little details, respect
          your preferences, and make sure no one is left out.
        </p>
        <p className="chapter-note">All you have to do is enjoy the surprise.</p>
        <ul className="legend">
          <li>
            <i className="lg-gold" /> Thoughtful matches
          </li>
          <li>
            <i className="lg-red" /> Respected boundaries
          </li>
        </ul>
      </section>

      {/* V — When plans change */}
      <section className="chapter ch-right ch-5" ref={set(5)}>
        <Eyebrow i={5} />
        <Reveal className="display chapter-headline" text="Plans change. The magic doesn't." active={on(5)} />
        <p className="body">
          Life happens, even during the holidays. If someone has to step away, SantaBridge thoughtfully rearranges the
          exchange.
        </p>
        <p className="chapter-note">Less disruption. More celebration.</p>
        <div className="stat-row">
          <div>
            <strong>Preserve.</strong>
          <span>Keep the surprises already planned, where possible</span>
          </div>
          <div>
            <strong>Protect.</strong>
            <span>Keep your match personal and private</span>
          </div>
        </div>
      </section>

      {/* VI — Your secret surprise */}
      <section className="chapter ch-center ch-6" ref={set(6)} id="start">
        <Eyebrow i={6} />
        <Reveal className="display display-xl" text="You’re invited" active={on(6)} />
        <p className="body center">Start an exchange or join one your friends have shared with you.</p>
        <div className="cta-row">
          <Link className="pill" to="/create">
            Create an event
          </Link>
          <Link className="pill pill-ghost" to="/join">
            Join with a code
          </Link>
        </div>
      </section>

      {/* VII — The grand reveal */}
      <section className="chapter ch-finale ch-7" ref={set(7)}>
        <Eyebrow i={7} />
        <p className="finale-brand">SANTABRIDGE</p>
        <Reveal className="display finale-headline" text="We handle the little things. You make the memories." active={on(7)} />
        <BridgeAnimation active={on(7)} />
        <motion.p className="brand-tagline" initial={{ opacity: 0, y: 10 }} animate={on(7) ? { opacity: 1, y: 0 } : { opacity: 0, y: 10 }} transition={{ duration: 0.8, delay: 0.6 }}>
          Sharing happiness this Christmas Eve.
        </motion.p>
        <div className="finale-bottom">
          <Link className="pill pill-gold" to="/create">
            Start your exchange
          </Link>
        </div>
      </section>

      <ChapterDots active={active} />

      <div className="hud">
        <div className="hud-chapter">
          <AnimatePresence mode="wait">
            <motion.span
              key={active}
              initial={{ y: 12, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ y: -12, opacity: 0 }}
              transition={{ duration: 0.45 }}
            >
              <b>{CHAPTERS[active].n}</b> {CHAPTERS[active].title}
            </motion.span>
          </AnimatePresence>
        </div>
        <div className="hud-progress">
          <i ref={bar} />
        </div>
        <button className="hud-skip" onClick={() => scrollToChapter(7)}>
          Skip to the reveal ↓
        </button>
      </div>
    </div>
  )
}

export function Loader({ ready }) {
  return (
    <AnimatePresence>
      {!ready && (
        <motion.div
          className="loader"
          initial={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 1.1, ease: 'easeInOut' } }}
        >
          <motion.span
            initial={{ opacity: 0, letterSpacing: '0.6em' }}
            animate={{ opacity: 1, letterSpacing: '0.32em' }}
            transition={{ duration: 1.6 }}
          >
            SHAKING THE SNOW GLOBE
          </motion.span>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
