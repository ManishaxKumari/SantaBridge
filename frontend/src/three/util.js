import * as THREE from 'three'

export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
/** 0 → 1 as x moves from a to b. */
export const seg = (x, a, b) => clamp((x - a) / (b - a))
export const lerp = (a, b, t) => a + (b - a) * t
export const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2)
export const easeOut = (t) => 1 - Math.pow(1 - t, 3)

/**
 * Interpolate per-chapter keyframes. Each chapter holds still around its centre
 * (the middle ~36% of the span) so copy can be read, then eases to the next.
 */
export function keyframes(k, frames) {
  const n = frames.length - 1
  const kk = clamp(k, 0, n)
  const i = Math.min(Math.floor(kk), n - 1)
  const t = easeInOut(seg(kk - i, 0.18, 0.82))
  const a = frames[i]
  const b = frames[i + 1]
  return a.map((v, j) => lerp(v, b[j], t))
}

function radialTexture(stops) {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const g = c.getContext('2d')
  const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64)
  stops.forEach(([o, a]) => gr.addColorStop(o, `rgba(255,255,255,${a})`))
  g.fillStyle = gr
  g.fillRect(0, 0, 128, 128)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

let glow
let dot
export const glowTexture = () =>
  (glow ??= radialTexture([
    [0, 1],
    [0.2, 0.55],
    [0.5, 0.14],
    [1, 0],
  ]))
export const dotTexture = () =>
  (dot ??= radialTexture([
    [0, 1],
    [0.45, 0.85],
    [0.75, 0.25],
    [1, 0],
  ]))

export function starShape(outer = 1, inner = 0.45, points = 5) {
  const s = new THREE.Shape()
  for (let i = 0; i <= points * 2; i++) {
    const r = i % 2 === 0 ? outer : inner
    const a = Math.PI / 2 + (i * Math.PI) / points
    const x = Math.cos(a) * r
    const y = Math.sin(a) * r
    if (i === 0) s.moveTo(x, y)
    else s.lineTo(x, y)
  }
  return s
}

/** Deterministic pseudo-random so layouts are stable between renders. */
export function rng(seed = 1) {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 4294967296
  }
}

export const isMobile = () => window.innerWidth < 768
