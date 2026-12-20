import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import gsap from 'gsap'
import { Link, useNavigate } from 'react-router-dom'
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
    <Tag className={className} aria-label={text}>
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

/** The giant title lives *behind* the WebGL canvas so the globe overlaps it. */
export function HeroTitle() {
  const ref = useRef()
  useLayoutEffect(() => {
    const letters = ref.current.querySelectorAll('.hero-letter')
    gsap.fromTo(
      letters,
      { yPercent: 105, opacity: 0 },
      { yPercent: 0, opacity: 1, duration: 1.6, ease: 'expo.out', stagger: 0.045, delay: 0.9 },
    )
    const tick = () => {
      const k = scroll.ks
      const o = 1 - seg(k, 0.12, 0.6)
      ref.current.style.opacity = String(o)
      ref.current.style.transform = `translate3d(0, ${-k * 16}vh, 0) scale(${1 + k * 0.08})`
      ref.current.style.visibility = o < 0.01 ? 'hidden' : 'visible'
    }
    gsap.ticker.add(tick)
    const fit = () => {
      const el = ref.current
      el.style.fontSize = '100px'
      const w = el.scrollWidth
      el.style.fontSize = `${(100 * window.innerWidth * 0.94) / w}px`
    }
    fit()
    document.fonts.ready.then(fit)
    window.addEventListener('resize', fit)
    return () => {
      gsap.ticker.remove(tick)
      window.removeEventListener('resize', fit)
    }
  }, [])
  return (
    <div className="hero-title-layer" aria-hidden="true">
      <div className="hero-title" ref={ref}>
        {'MERRY CHRISTMAS'.split('').map((c, i) => (
          <span className="hero-mask" key={i}>
            <span className="hero-letter">{c === ' ' ? ' ' : c}</span>
          </span>
        ))}
      </div>
    </div>
  )
}

function DiscoverButton() {
  return (
    <button className="discover" onClick={() => scrollToChapter(1)} aria-label="Discover the magic: start the story">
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
      <a className="brand" href="#" onClick={(e) => (e.preventDefault(), scrollToChapter(0))}>
        Secret Santa, <em>Sorted</em>
        <sup>✶</sup>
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
        <button className="pill pill-small" onClick={() => navigate('/create')}>
          Create event
        </button>
      </div>
    </header>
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
        <div className="hero-left">
          <Reveal as="p" className="hero-copy" text="Make every gift a little more magical." active={on(0)} delay={1.4} />
          <motion.p
            className="hero-meta"
            initial={{ opacity: 0 }}
            animate={{ opacity: ready ? 1 : 0 }}
            transition={{ delay: 2, duration: 1.2 }}
          >
            Private wishlists · Fair draws · Graceful dropouts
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
          Friends in different cities, one private exchange. Set the budget and the dates, share an invite link, and
          let the snow settle.
        </p>
      </section>

      {/* II — A world of surprises */}
      <section className="chapter ch-bottom-left ch-2" ref={set(2)}>
        <Eyebrow i={2} />
        <Reveal className="display" text="A world of surprises" active={on(2)} />
        <p className="body">
          Inside every exchange lives a tiny world: wishlists only your Santa can read, quiet preferences, and gifts
          nobody sees coming.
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
              <p>Name it, set a budget and deadline, invite with one link.</p>
            </div>
          </li>
          <li>
            <span className="step-n">02</span>
            <div>
              <h3>Write a wishlist</h3>
              <p>Sizes, wishes, gift ideas. Visible only to whoever draws you.</p>
            </div>
          </li>
          <li>
            <span className="step-n">03</span>
            <div>
              <h3>Shape the draw</h3>
              <p>Who you’d love to hear from, and who is off-limits, both ways.</p>
            </div>
          </li>
        </ol>
      </section>

      {/* IV — The perfect match */}
      <section className="chapter ch-left ch-4" ref={set(4)}>
        <Eyebrow i={4} />
        <Reveal className="display display-line" text="The perfect match" active={on(4)} />
        <p className="body">
          Everyone gives once and receives once. Off-limits pairs are never drawn. A weighted bipartite matching
          honours as many preferences as the rules allow, and says so plainly when a draw is impossible.
        </p>
        <ul className="legend">
          <li>
            <i className="lg-gold" /> Secret assignment
          </li>
          <li>
            <i className="lg-red" /> Off-limits: Rahul cannot gift priya
          </li>
        </ul>
      </section>

      {/* V — When plans change */}
      <section className="chapter ch-right ch-5" ref={set(5)}>
        <Eyebrow i={5} />
        <Reveal className="display display-line" text="When plans change" active={on(5)} />
        <p className="body">
          Kabir can’t make it. Instead of redrawing everyone, only the links that must move are re-routed. Rahul now
          gifts Dev, and nobody else’s secret changes.
        </p>
        <div className="stat-row">
          <div>
            <strong>6 / 7</strong>
            <span>assignments preserved</span>
          </div>
          <div>
            <strong>1</strong>
            <span>person privately notified</span>
          </div>
        </div>
      </section>

      {/* VI — Your secret surprise */}
      <section className="chapter ch-center ch-6" ref={set(6)} id="start">
        <Eyebrow i={6} />
        <Reveal className="display display-xl" text="You’re invited" active={on(6)} />
        <p className="body center">Start a new exchange in a minute, or join your friends with their invite code.</p>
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
        <Reveal className="display display-xxl" text="Secret Santa, Sorted." active={on(7)} />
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
