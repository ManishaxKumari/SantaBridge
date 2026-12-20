import { Component, useCallback, useEffect, useRef, useState } from 'react'
import Experience from '../three/Experience.jsx'
import Overlay, { Loader } from '../ui/Overlay.jsx'
import CinematicIntro, { introWasSeen } from '../ui/CinematicIntro.jsx'
import { initScroll } from '../scroll.js'
import BrandLogo from '../brand/BrandLogo.jsx'

class SceneBoundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() { return { failed: true } }

  componentDidCatch(error) {
    console.error('The landing scene could not be rendered.', error)
    this.props.onFailure(error)
  }

  render() {
    return this.state.failed ? <div className="scene-fallback" aria-hidden="true" /> : this.props.children
  }
}

function shouldPlayIntro() {
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  return !reduced && !introWasSeen()
}

export default function Landing() {
  const track = useRef(null)
  const controllerRef = useRef({ progress: 0 })
  const [journey, setJourney] = useState(() => {
    const active = shouldPlayIntro()
    return { active, landing: !active }
  })
  const [canvasReady, setCanvasReady] = useState(false)
  const [introSceneReady, setIntroSceneReady] = useState(false)
  const [ready, setReady] = useState(false)

  const beginLanding = useCallback(() => {
    setJourney((current) => current.landing ? current : { ...current, landing: true })
  }, [])
  const finishIntro = useCallback(() => {
    setJourney({ active: false, landing: true })
  }, [])
  const failScene = useCallback((error) => {
    if (error) console.warn(error.message)
    setJourney({ active: false, landing: true })
    setCanvasReady(true)
    setReady(true)
  }, [])
  const markCanvasReady = useCallback(() => setCanvasReady(true), [])
  const markIntroSceneReady = useCallback(() => setIntroSceneReady(true), [])

  useEffect(() => {
    if (!journey.landing) return undefined
    return initScroll(track.current)
  }, [journey.landing])

  useEffect(() => {
    if (!journey.landing || !canvasReady) return undefined
    let live = true
    const minDelay = new Promise((resolve) => window.setTimeout(resolve, 450))
    const fonts = Promise.race([document.fonts.ready, new Promise((resolve) => window.setTimeout(resolve, 2200))])
    Promise.all([minDelay, fonts]).then(() => live && setReady(true))
    return () => { live = false }
  }, [journey.landing, canvasReady])

  return (
    <>
      <div className="bg" aria-hidden="true" />
      <div className="stage" aria-hidden="true">
        <SceneBoundary key={journey.active && !journey.landing ? 'intro-canvas' : 'landing-canvas'} onFailure={failScene}>
          <Experience
            introActive={journey.active && !journey.landing}
            introController={controllerRef}
            onReady={markCanvasReady}
            onIntroSceneReady={markIntroSceneReady}
            onError={failScene}
          />
        </SceneBoundary>
      </div>
      <div className="grain" aria-hidden="true" />
      <div className="vignette" aria-hidden="true" />
      {journey.landing && <Overlay ready={ready} />}
      {journey.active && !journey.landing && (
        <CinematicIntro
          sceneReady={introSceneReady}
          controllerRef={controllerRef}
          onLandingStart={beginLanding}
          onComplete={finishIntro}
        />
      )}

      <main id="track" ref={track} className="track" />

      <footer className="footer">
        <div className="footer-inner">
          <p className="footer-brand"><BrandLogo variant="horizontal" /></p>
          <p className="footer-tagline">Sharing happiness this Christmas Eve.</p>
          <p>Thoughtful gift exchanges, made easier to bring together.</p>
          <p className="footer-small">Some surprises are worth keeping.</p>
        </div>
      </footer>
      <Loader ready={ready || journey.active} />
    </>
  )
}
