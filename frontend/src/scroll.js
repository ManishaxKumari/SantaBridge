import Lenis from 'lenis'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

gsap.registerPlugin(ScrollTrigger)

/** Hero (0) plus seven story chapters (1–7). */
export const CHAPTER_COUNT = 8

/**
 * Shared, mutable scroll state read every frame by the 3D scene and the overlay.
 * k  = raw chapter position (0 … 7) from ScrollTrigger.
 * ks = damped chapter position used for rendering (cinematic inertia).
 * shake = how hard the globe is being "shaken" by fast scrolling.
 */
export const scroll = { progress: 0, k: 0, ks: 0, shake: 0 }

let lenis = null

export function initScroll(trackEl) {
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  lenis = new Lenis({ lerp: reduce ? 1 : 0.09, smoothWheel: !reduce })
  lenis.on('scroll', ScrollTrigger.update)
  const tick = (time) => lenis.raf(time * 1000)
  gsap.ticker.add(tick)
  gsap.ticker.lagSmoothing(0)

  const st = ScrollTrigger.create({
    trigger: trackEl,
    start: 'top top',
    end: 'bottom bottom',
    onUpdate: (self) => {
      scroll.progress = self.progress
      scroll.k = self.progress * (CHAPTER_COUNT - 1)
    },
  })

  return () => {
    st.kill()
    gsap.ticker.remove(tick)
    lenis.destroy()
    lenis = null
  }
}

export function scrollToChapter(index, { immediate = false } = {}) {
  const track = document.getElementById('track')
  if (!track) return
  const max = track.offsetHeight - window.innerHeight
  const y = track.offsetTop + (max * index) / (CHAPTER_COUNT - 1)
  if (lenis) lenis.scrollTo(y, { duration: immediate ? 0 : 2.4, immediate })
  else window.scrollTo(0, y)
}
