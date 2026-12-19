import { useEffect, useRef, useState } from 'react'
import Experience from '../three/Experience.jsx'
import Overlay, { HeroTitle, Loader } from '../ui/Overlay.jsx'
import { initScroll } from '../scroll.js'

export default function Landing() {
  const track = useRef()
  const [canvasReady, setCanvasReady] = useState(false)
  const [ready, setReady] = useState(false)

  useEffect(() => initScroll(track.current), [])

  useEffect(() => {
    if (!canvasReady) return
    let live = true
    const minDelay = new Promise((r) => setTimeout(r, 900))
    // Don't let a slow font CDN hold the intro hostage.
    const fonts = Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 2500))])
    Promise.all([minDelay, fonts]).then(() => live && setReady(true))
    return () => {
      live = false
    }
  }, [canvasReady])

  return (
    <>
      <div className="bg" aria-hidden="true" />
      <HeroTitle />
      <div className="stage" aria-hidden="true">
        <Experience onReady={() => setCanvasReady(true)} />
      </div>
      <div className="grain" aria-hidden="true" />
      <div className="vignette" aria-hidden="true" />
      <Overlay ready={ready} />

      {/* The tall scroll track that drives the whole story. */}
      <main id="track" ref={track} className="track" />

      <footer className="footer">
        <div className="footer-inner">
          <p className="footer-brand">
            Secret Santa, <em>Sorted</em>
          </p>
          <p>Privacy-first, constraint-aware gift exchanges. Built for Amazon Winter Hacks.</p>
          <p className="footer-small">Assignments are drawn and stored on the server. Only you can see who you’re gifting.</p>
        </div>
      </footer>
      <Loader ready={ready} />
    </>
  )
}
