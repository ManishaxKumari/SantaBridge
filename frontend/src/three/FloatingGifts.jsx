import { useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import { scroll } from '../scroll.js'
import { easeOut, seg } from './util.js'
import { Present } from './SnowGlobe.jsx'

/** Chapter III: gift boxes drifting at different depths for parallax. */
const GIFTS = [
  { p: [-2.4, 1.0, 3.0], s: 0.55, c: '#9d1725', spin: 0.4 },
  { p: [2.5, -0.7, 3.4], s: 0.6, c: '#D8B477', spin: -0.3 },
  { p: [-0.9, -1.55, 4.3], s: 0.42, c: '#fff0d9', spin: 0.5 },
  { p: [1.6, 1.7, 1.4], s: 0.48, c: '#650D19', spin: -0.45 },
  { p: [-3.6, -1.5, 0.4], s: 0.62, c: '#D8B477', spin: 0.25 },
  { p: [3.9, 2.0, -1.4], s: 0.7, c: '#9d1725', spin: -0.2 },
]

export default function FloatingGifts() {
  const refs = useRef([])
  const root = useRef()
  useFrame(({ clock }) => {
    const k = scroll.ks
    const show = easeOut(seg(k, 2.25, 2.95)) * (1 - seg(k, 3.45, 3.9))
    if (root.current) root.current.visible = show > 0.001
    if (show <= 0.001) return
    const t = clock.elapsedTime
    refs.current.forEach((g, i) => {
      if (!g) return
      const { p, spin } = GIFTS[i]
      const depth = (p[2] + 2) / 6 // nearer gifts travel further: parallax
      g.position.set(
        p[0] * (1.6 - show * 0.6),
        p[1] + Math.sin(t * 0.8 + i) * 0.12 - (k - 3) * 2.2 * depth,
        p[2],
      )
      g.rotation.set(Math.sin(t * 0.5 + i) * 0.25, t * spin + i, Math.cos(t * 0.4 + i) * 0.15)
      g.scale.setScalar(show)
    })
  })
  return (
    <group ref={root}>
      {GIFTS.map((g, i) => (
        <group key={i} ref={(el) => (refs.current[i] = el)}>
          <group position={[0, -g.s * 0.45, 0]}>
            <Present size={g.s} color={g.c} />
          </group>
        </group>
      ))}
    </group>
  )
}
