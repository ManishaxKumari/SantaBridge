import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { scroll } from '../scroll.js'
import { easeInOut, easeOut, glowTexture, lerp, seg } from './util.js'

/**
 * Chapters III–V. Ornaments float in (III), settle into a ring of participant
 * nodes and golden giver→recipient arcs draw a valid draw (IV), then Kabir
 * withdraws and only the arcs that must change are re-routed (V).
 *
 * The example mirrors the backend's minimum-change recovery:
 *   draw:      Priya→Ayan, Rahul→Kabir, Sourav→Priya, Ayan→Ishita,
 *              Meera→Rahul, Kabir→Dev, Ishita→Sourav, Dev→Meera
 *   forbidden: Rahul→Priya
 *   Kabir withdraws → only Rahul changes (Rahul→Dev); 6 of 7 givers keep theirs.
 */
export const NAMES = ['Priya', 'Rahul', 'Sourav', 'Ayan', 'Meera', 'Kabir', 'Ishita', 'Dev']
const ASSIGN = [3, 5, 0, 6, 1, 7, 2, 4]
const DROPPED = 5
const RING_R = 1.6

const SCATTER = [
  [-3.3, 1.7, 1.4],
  [2.9, 2.0, -0.6],
  [-1.5, -1.8, 2.6],
  [3.7, -1.3, 1.1],
  [-4.4, -0.3, -1.6],
  [1.1, 2.7, -2.6],
  [0.5, -2.5, 0.4],
  [4.7, 0.7, -2.9],
]

const ring = NAMES.map((_, i) => {
  const a = Math.PI / 2 - (i * Math.PI * 2) / NAMES.length
  return new THREE.Vector3(Math.cos(a) * RING_R, Math.sin(a) * RING_R * 0.9, 0)
})

const TUBE_SEG = 90
const RADIAL = 6

function makeCurve(a, b) {
  const pa = ring[a]
  const pb = ring[b]
  const ctrl = new THREE.Vector3((pa.x + pb.x) * 0.15, (pa.y + pb.y) * 0.15, 1.15)
  const sa = pa.clone().add(ctrl.clone().sub(pa).normalize().multiplyScalar(0.3))
  const sb = pb.clone().add(ctrl.clone().sub(pb).normalize().multiplyScalar(0.3))
  return new THREE.QuadraticBezierCurve3(sa, ctrl, sb)
}

const exitK = (k) => 1 - seg(k, 5.18, 5.38)

const EDGES = [
  ...ASSIGN.map((to, from) => {
    const s = 3.66 + from * 0.022
    const dropped = from === DROPPED || to === DROPPED
    return {
      from,
      to,
      kind: dropped ? 'dropped' : 'kept',
      f: (k) => seg(k, s, s + 0.15) * (dropped ? 1 - seg(k, 4.4, 4.58) : 1) * exitK(k),
    }
  }),
  { from: 1, to: 7, kind: 'new', f: (k) => seg(k, 4.74, 4.98) * exitK(k) },
  { from: 1, to: 0, kind: 'forbidden', f: (k) => seg(k, 3.8, 3.95) * (1 - seg(k, 4.3, 4.46)) },
]

const COLORS = {
  kept: new THREE.Color('#f0c879').multiplyScalar(1.35),
  dropped: new THREE.Color('#f0c879').multiplyScalar(1.35),
  new: new THREE.Color('#fff4e0').multiplyScalar(1.8),
  forbidden: new THREE.Color('#ff3347').multiplyScalar(1.2),
}

function Edge({ edge, index }) {
  const mesh = useRef()
  const bead = useRef()
  const { geo, curve, mat } = useMemo(() => {
    const curve = makeCurve(edge.from, edge.to)
    const radius = edge.kind === 'forbidden' ? 0.007 : edge.kind === 'new' ? 0.016 : 0.012
    const geo = new THREE.TubeGeometry(curve, TUBE_SEG, radius, RADIAL)
    const mat = new THREE.MeshBasicMaterial({
      color: COLORS[edge.kind],
      toneMapped: false,
      transparent: edge.kind === 'forbidden',
      opacity: edge.kind === 'forbidden' ? 0.75 : 1,
    })
    return { geo, curve, mat }
  }, [edge])

  useFrame(({ clock }) => {
    const f = edge.f(scroll.ks)
    const m = mesh.current
    if (!m) return
    m.visible = f > 0.002
    geo.setDrawRange(0, Math.floor(f * TUBE_SEG) * RADIAL * 6)
    if (edge.kind === 'forbidden') mat.opacity = 0.45 + Math.sin(clock.elapsedTime * 6) * 0.3
    const b = bead.current
    if (b) {
      const travelling = edge.kind !== 'forbidden' && f > 0.97
      b.visible = travelling
      if (travelling) {
        const t = (clock.elapsedTime * 0.32 + index * 0.17) % 1
        b.position.copy(curve.getPoint(t))
        b.material.opacity = Math.sin(t * Math.PI) * 0.95
      }
    }
  })

  return (
    <>
      <mesh ref={mesh} geometry={geo} material={mat} />
      <sprite ref={bead} scale={[0.32, 0.32, 1]}>
        <spriteMaterial
          map={glowTexture()}
          color={edge.kind === 'new' ? '#ffffff' : '#ffd88f'}
          transparent
          depthWrite={false}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
        />
      </sprite>
    </>
  )
}

function useOrnamentMaterials() {
  return useMemo(
    () => [
      new THREE.MeshStandardMaterial({ color: '#D8B477', metalness: 1, roughness: 0.18, envMapIntensity: 1.8 }),
      new THREE.MeshPhysicalMaterial({ color: '#9d1725', roughness: 0.12, metalness: 0.2, clearcoat: 1, clearcoatRoughness: 0.05 }),
      new THREE.MeshPhysicalMaterial({
        color: '#fff0d9',
        roughness: 0.25,
        metalness: 0.1,
        clearcoat: 1,
        iridescence: 0.6,
        iridescenceIOR: 1.4,
        sheen: 0.6,
        sheenColor: new THREE.Color('#ffd7b0'),
      }),
    ],
    [],
  )
}

function Ornament({ index, mats, cap, labels }) {
  const g = useRef()
  const halo = useRef()
  const out = ring[index].clone().normalize()
  const anchor = useMemo(() => new THREE.Vector3(), [])

  useFrame(({ clock, camera, size }) => {
    const k = scroll.ks
    const t = clock.elapsedTime
    const l = labels.current?.[index]
    const show = easeOut(seg(k, 2.4, 3.05))
    const toRing = easeInOut(seg(k, 3.1, 3.68))
    const exit = easeInOut(seg(k, 5.2, 5.7))
    const drop = index === DROPPED ? easeInOut(seg(k, 4.55, 4.78)) : 0
    const grp = g.current
    if (!grp) return
    grp.visible = show > 0.001 && exit < 0.999
    if (!grp.visible) {
      if (l) l.style.opacity = '0'
      return
    }

    const sc = SCATTER[index]
    const depth = (sc[2] + 3) / 6
    const sx = sc[0] * (1.5 - show * 0.5)
    const sy = sc[1] + Math.sin(t * 0.7 + index) * 0.15 - (k - 3) * 1.8 * depth
    const sz = sc[2]
    const r = ring[index]
    const float = Math.sin(t * 1.1 + index * 0.8) * 0.04
    const spread = 1 + exit * 1.8
    grp.position.set(
      lerp(sx, r.x, toRing) * spread,
      lerp(sy, r.y + float, toRing) * spread - drop * 0.45,
      lerp(sz, r.z, toRing) + exit * 2,
    )
    grp.rotation.y = t * 0.4 + index
    grp.rotation.z = Math.sin(t * 0.6 + index) * 0.15 * (1 - toRing)
    grp.scale.setScalar(show * (1 - exit) * (1 - drop * 0.6) * lerp(1.15, 1, toRing))

    if (halo.current) halo.current.material.opacity = toRing * (1 - drop) * 0.35
    if (l) {
      const o = seg(k, 3.55, 3.75) * (1 - seg(k, 5.15, 5.3))
      l.style.opacity = String(o)
      l.classList.toggle('is-out', drop > 0.5)
      if (o > 0) {
        anchor.copy(grp.position).addScaledVector(out, 0.62)
        anchor.project(camera)
        const x = (anchor.x * 0.5 + 0.5) * size.width
        const y = (-anchor.y * 0.5 + 0.5) * size.height
        l.style.transform = `translate3d(${x}px, ${y}px, 0) translate(-50%, -50%)`
      }
    }
  })

  return (
    <group ref={g}>
      <mesh material={mats[index % 3]}>
        <sphereGeometry args={[0.26, 48, 32]} />
      </mesh>
      <mesh material={cap} position={[0, 0.275, 0]}>
        <cylinderGeometry args={[0.065, 0.075, 0.07, 24]} />
      </mesh>
      <mesh material={cap} position={[0, 0.33, 0]}>
        <torusGeometry args={[0.032, 0.009, 8, 24]} />
      </mesh>
      <sprite ref={halo} scale={[1.3, 1.3, 1]} position={[0, 0, -0.2]}>
        <spriteMaterial map={glowTexture()} color="#ffc977" transparent opacity={0} depthWrite={false} blending={THREE.AdditiveBlending} />
      </sprite>
    </group>
  )
}

/** Plain DOM labels positioned from 3D each frame (no extra React roots). */
function useLabels() {
  const labels = useRef([])
  useEffect(() => {
    const layer = document.createElement('div')
    layer.className = 'node-labels'
    layer.setAttribute('aria-hidden', 'true')
    labels.current = NAMES.map((name) => {
      const el = document.createElement('div')
      el.className = 'node-label'
      el.textContent = name
      el.style.opacity = '0'
      layer.appendChild(el)
      return el
    })
    document.body.appendChild(layer)
    return () => layer.remove()
  }, [])
  return labels
}

export default function MatchGraph() {
  const mats = useOrnamentMaterials()
  const cap = mats[0]
  const labels = useLabels()
  return (
    <group>
      {NAMES.map((_, i) => (
        <Ornament key={i} index={i} mats={mats} cap={cap} labels={labels} />
      ))}
      {EDGES.map((e, i) => (
        <Edge key={i} edge={e} index={i} />
      ))}
    </group>
  )
}
