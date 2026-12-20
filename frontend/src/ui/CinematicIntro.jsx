import { useEffect, useRef, useState } from 'react'
import gsap from 'gsap'
import BrandLogo from '../brand/BrandLogo.jsx'

export const INTRO_PHASES = Object.freeze({
  PREPARING: 'PREPARING',
  BRIDGE_REVEAL: 'BRIDGE_REVEAL',
  SANTA_JOURNEY: 'SANTA_JOURNEY',
  BRAND_REVEAL: 'BRAND_REVEAL',
  HERO_TRANSITION: 'HERO_TRANSITION',
  COMPLETE: 'COMPLETE',
})

// Bump this when the intro changes so visitors who saw an older broken draft
// still get the corrected animation once in their current browser session.
const SESSION_KEY = 'santabridge.brand-intro-seen.v2'
export const introWasSeen = () => {
  try { return sessionStorage.getItem(SESSION_KEY) === '1' } catch { return false }
}

export default function CinematicIntro({ sceneReady, controllerRef, onLandingStart, onComplete }) {
  const [phase, setPhase] = useState(INTRO_PHASES.PREPARING)
  const rootRef = useRef(null)
  const brandRef = useRef(null)
  const timelineRef = useRef(null)
  const finishedRef = useRef(false)

  useEffect(() => {
    const htmlOverflow = document.documentElement.style.overflow
    const bodyOverflow = document.body.style.overflow
    document.documentElement.style.overflow = 'hidden'
    document.body.style.overflow = 'hidden'
    return () => {
      document.documentElement.style.overflow = htmlOverflow
      document.body.style.overflow = bodyOverflow
      timelineRef.current?.kill()
    }
  }, [])

  const finish = () => {
    if (finishedRef.current) return
    finishedRef.current = true
    timelineRef.current?.kill()
    setPhase(INTRO_PHASES.COMPLETE)
    try { sessionStorage.setItem(SESSION_KEY, '1') } catch { /* session storage can be disabled */ }
    onLandingStart()
    onComplete()
  }

  useEffect(() => {
    if (!sceneReady || timelineRef.current || finishedRef.current) return
    controllerRef.current.progress = 0
    const timeline = gsap.timeline({ onComplete: finish })
    timelineRef.current = timeline
    timeline.call(() => setPhase(INTRO_PHASES.BRIDGE_REVEAL), [], 0)
    timeline.call(() => setPhase(INTRO_PHASES.SANTA_JOURNEY), [], 0.2)
    timeline.call(() => setPhase(INTRO_PHASES.BRAND_REVEAL), [], 1.02)
    timeline.call(() => {
      setPhase(INTRO_PHASES.HERO_TRANSITION)
      onLandingStart()
    }, [], 1.55)
    timeline.to(controllerRef.current, { progress: 2, duration: 2, ease: 'none' }, 0)
    timeline.fromTo(brandRef.current, { autoAlpha: 0, y: 8, scale: 0.99 }, { autoAlpha: 1, y: 0, scale: 1, duration: 0.32, ease: 'power2.out' }, 1.03)
    timeline.to(rootRef.current, { autoAlpha: 0, duration: 0.45, ease: 'power1.inOut' }, 1.55)
    return () => {
      timeline.kill()
      if (timelineRef.current === timeline) timelineRef.current = null
    }
  }, [sceneReady, controllerRef, onLandingStart])

  useEffect(() => {
    const skipOnKey = (event) => {
      if (event.key === 'Escape') finish()
    }
    window.addEventListener('keydown', skipOnKey)
    return () => window.removeEventListener('keydown', skipOnKey)
  })

  return (
    <div className="cinematic-intro" ref={rootRef} data-phase={phase} role="region" aria-label="SantaBridge introduction">
      <p className="intro-caption" aria-live="polite">{phase === INTRO_PHASES.PREPARING ? 'Preparing your Christmas Eve' : ''}</p>
      <div className="intro-brand" ref={brandRef}>
        <BrandLogo variant="primary" size="large" />
      </div>
      <button className="intro-skip" type="button" onClick={finish} aria-label="Skip the SantaBridge introduction">Skip intro <span aria-hidden="true">↗</span></button>
    </div>
  )
}
