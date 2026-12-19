import { useMemo, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { Sparkles } from '@react-three/drei'
import * as THREE from 'three'
import { scroll } from '../scroll.js'
import { clamp, dotTexture, easeInOut, easeOut, glowTexture, isMobile, keyframes, rng, seg, starShape } from './util.js'

/** Globe placement per chapter: [x, y, z, scale, rotationY]. */
const GLOBE = [
  [0, -0.45, 0, 1, 0],
  [1.25, -0.35, 0, 1, -0.35],
  [0, -0.3, 0, 1, 0],
  [-3.4, -0.7, -3.5, 0.85, 0.35],
  // IV and V: small, beside the match ring (opposite the copy), never behind it.
  [3.5, -1.3, 0, 0.42, -0.35],
  [-3.45, -1.3, 0, 0.42, 0.35],
  [-6.4, -0.4, -11, 0.7, 0.65],
  [0, -0.45, 0, 1, 0],
]

/** Narrow screens: copy sits under the ring, so the globe steps out of the way. */
const GLOBE_NARROW = GLOBE.map((g) => [...g])
GLOBE_NARROW[3] = [-1.7, 1.35, -3.5, 0.62, 0.35]
GLOBE_NARROW[4] = [2.55, -2.25, 0, 0.32, -0.35]
GLOBE_NARROW[5] = [2.55, -2.25, 0, 0.32, -0.35]
GLOBE_NARROW[6] = [-9.5, -0.4, -11, 0.7, 0.65]
/** Phones: no room beside the ring, so the globe waits out of frame. */
const GLOBE_PHONE = GLOBE_NARROW.map((g) => [...g])
GLOBE_PHONE[4] = [3.5, 10, -10, 0.3, -0.35]
GLOBE_PHONE[5] = [3.5, 10, -10, 0.3, -0.35]

/** 0 at each chapter, 1 mid-transition (same easing as keyframes()). */
const transit = (k) => Math.sin(Math.PI * easeInOut(seg(k - Math.floor(k), 0.18, 0.82)))

const R = 1.6 // glass radius
const MOUND_R = 1.08
const MOUND_Y = -1.15
const MOUND_H = 0.27
export const groundY = (x, z) =>
  MOUND_Y + MOUND_H * Math.sqrt(Math.max(0, 1 - (x * x + z * z) / (MOUND_R * MOUND_R)))

const GOLD = '#D8B477'

function useMaterials() {
  return useMemo(
    () => ({
      glass: new THREE.MeshPhysicalMaterial({
        color: '#ffffff',
        roughness: 0.03,
        metalness: 0,
        transparent: true,
        opacity: 0.16,
        clearcoat: 1,
        clearcoatRoughness: 0.03,
        envMapIntensity: 2.4,
        depthWrite: false,
      }),
      velvet: new THREE.MeshPhysicalMaterial({
        color: '#33060d',
        roughness: 0.85,
        sheen: 0.8,
        sheenColor: new THREE.Color('#b8283a'),
        sheenRoughness: 0.45,
      }),
      gold: new THREE.MeshStandardMaterial({ color: GOLD, metalness: 1, roughness: 0.22, envMapIntensity: 1.6 }),
      snow: new THREE.MeshStandardMaterial({ color: '#fff3e6', roughness: 0.92 }),
      tree: new THREE.MeshStandardMaterial({ color: '#f4e5d4', roughness: 0.7 }),
      bark: new THREE.MeshStandardMaterial({ color: '#4a1f17', roughness: 0.9 }),
      wall: new THREE.MeshStandardMaterial({ color: '#7d1620', roughness: 0.65 }),
      window: new THREE.MeshStandardMaterial({
        color: '#ffcf8a',
        emissive: '#ffb45c',
        emissiveIntensity: 2.6,
        toneMapped: false,
      }),
      door: new THREE.MeshStandardMaterial({ color: '#3a0a10', roughness: 0.6, emissive: '#ff8a3c', emissiveIntensity: 0.25 }),
      bauble: new THREE.MeshPhysicalMaterial({
        color: '#b3121f',
        roughness: 0.18,
        metalness: 0.25,
        clearcoat: 1,
        clearcoatRoughness: 0.08,
      }),
      starGold: new THREE.MeshStandardMaterial({
        color: '#f3d394',
        emissive: '#d8a24a',
        emissiveIntensity: 0.9,
        metalness: 0.8,
        roughness: 0.25,
      }),
    }),
    [],
  )
}

const fresnelMaterial = () =>
  new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: { uColor: { value: new THREE.Color('#ffe7c4') }, uOpacity: { value: 0.85 } },
    vertexShader: /* glsl */ `
      varying vec3 vN; varying vec3 vV;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vN = normalize(mat3(modelMatrix) * normal);
        vV = normalize(cameraPosition - wp.xyz);
        gl_Position = projectionMatrix * viewMatrix * wp;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor; uniform float uOpacity;
      varying vec3 vN; varying vec3 vV;
      void main() {
        float f = pow(1.0 - abs(dot(normalize(vN), normalize(vV))), 3.2);
        gl_FragColor = vec4(uColor, f * uOpacity);
      }`,
  })

function Glass({ m }) {
  const fresnel = useMemo(fresnelMaterial, [])
  const streak = useMemo(
    () =>
      new THREE.MeshBasicMaterial({
        color: '#fff6ea',
        transparent: true,
        opacity: 0.45,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }),
    [],
  )
  return (
    <group>
      <mesh material={m.glass} renderOrder={10}>
        <sphereGeometry args={[R, 96, 64]} />
      </mesh>
      <mesh material={fresnel} renderOrder={11}>
        <sphereGeometry args={[R * 1.004, 96, 64]} />
      </mesh>
      {/* Studio-window reflection streaks across the front of the glass. */}
      <mesh material={streak} position={[0, 0, 0.69]} rotation={[0, 0, 2.0]} renderOrder={12}>
        <torusGeometry args={[1.445, 0.016, 8, 48, 0.85]} />
      </mesh>
      <mesh material={streak} position={[0, 0, 0.99]} rotation={[0, 0, 2.2]} renderOrder={12}>
        <torusGeometry args={[1.255, 0.008, 8, 48, 0.55]} />
      </mesh>
      <sprite position={[-0.72, 0.78, 1.25]} scale={[0.55, 0.85, 1]} renderOrder={12}>
        <spriteMaterial map={glowTexture()} transparent opacity={0.22} depthWrite={false} blending={THREE.AdditiveBlending} />
      </sprite>
    </group>
  )
}

function Base({ m }) {
  const lathe = useMemo(() => {
    const pts = [
      [0, -1.18],
      [1.12, -1.18],
      [1.18, -1.22],
      [1.2, -1.3],
      [1.22, -1.48],
      [1.27, -1.72],
      [1.33, -1.9],
      [1.38, -2.0],
      [1.38, -2.12],
      [0, -2.12],
    ].map(([x, y]) => new THREE.Vector2(x, y))
    return new THREE.LatheGeometry(pts, 96)
  }, [])
  return (
    <group>
      <mesh geometry={lathe} material={m.velvet} />
      <mesh material={m.gold} position={[0, -1.2, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.14, 0.035, 16, 96]} />
      </mesh>
      <mesh material={m.gold} position={[0, -2.0, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.38, 0.04, 16, 120]} />
      </mesh>
      <mesh material={m.gold} position={[0, -1.6, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[1.235, 0.012, 8, 120]} />
      </mesh>
    </group>
  )
}

function Tree({ m }) {
  const tiers = [
    [0.52, 0.55, 0.34],
    [0.42, 0.5, 0.62],
    [0.32, 0.44, 0.88],
    [0.21, 0.36, 1.1],
  ]
  const baubles = useMemo(() => {
    const r = rng(7)
    const out = []
    tiers.forEach(([rad, h, cy], ti) => {
      const n = [9, 7, 5, 3][ti]
      for (let i = 0; i < n; i++) {
        const u = 0.12 + r() * 0.55
        const a = (i / n) * Math.PI * 2 + r() * 0.6 + ti
        const y = cy - h / 2 + u * h
        const rr = rad * (1 - u) * 1.02 + 0.015
        out.push({ p: [Math.cos(a) * rr, y, Math.sin(a) * rr], s: 0.03 + r() * 0.022, gold: r() > 0.6 })
      }
    })
    return out
  }, [])

  const { garland, lights } = useMemo(() => {
    const pts = []
    for (let i = 0; i <= 160; i++) {
      const s = i / 160
      const y = 0.12 + s * 1.12
      const rad = 0.53 * (1 - s * 0.88) + 0.02
      const a = s * Math.PI * 2 * 4.5
      pts.push(new THREE.Vector3(Math.cos(a) * rad, y, Math.sin(a) * rad))
    }
    const curve = new THREE.CatmullRomCurve3(pts)
    const garland = new THREE.TubeGeometry(curve, 320, 0.0065, 5)
    const lp = new Float32Array(46 * 3)
    for (let i = 0; i < 46; i++) {
      const v = curve.getPoint((i + 0.5) / 46)
      lp.set([v.x * 1.04, v.y, v.z * 1.04], i * 3)
    }
    const lights = new THREE.BufferGeometry()
    lights.setAttribute('position', new THREE.BufferAttribute(lp, 3))
    return { garland, lights }
  }, [])

  const star = useMemo(() => {
    const g = new THREE.ExtrudeGeometry(starShape(0.11, 0.048), {
      depth: 0.03,
      bevelEnabled: true,
      bevelSize: 0.012,
      bevelThickness: 0.012,
      bevelSegments: 2,
    })
    g.center()
    return g
  }, [])

  const lightsMat = useRef()
  const starRef = useRef()
  useFrame(({ clock }) => {
    const t = clock.elapsedTime
    if (lightsMat.current) lightsMat.current.opacity = 0.75 + Math.sin(t * 2.3) * 0.2
    if (starRef.current) starRef.current.rotation.y = t * 0.6
  })

  return (
    <group position={[-0.36, groundY(-0.36, -0.2) - 0.02, -0.2]}>
      <mesh material={m.bark} position={[0, 0.07, 0]}>
        <cylinderGeometry args={[0.05, 0.065, 0.16, 12]} />
      </mesh>
      {tiers.map(([rad, h, cy], i) => (
        <mesh key={i} material={m.tree} position={[0, cy, 0]}>
          <coneGeometry args={[rad, h, 48, 1]} />
        </mesh>
      ))}
      <mesh geometry={garland} material={m.gold} />
      <points geometry={lights}>
        <pointsMaterial
          ref={lightsMat}
          map={dotTexture()}
          size={0.06}
          color="#ffd08a"
          transparent
          depthWrite={false}
          blending={THREE.AdditiveBlending}
          toneMapped={false}
        />
      </points>
      {baubles.map((b, i) => (
        <mesh key={i} position={b.p} material={b.gold ? m.gold : m.bauble}>
          <sphereGeometry args={[b.s, 16, 12]} />
        </mesh>
      ))}
      <group position={[0, 1.36, 0]}>
        <mesh ref={starRef} geometry={star} material={m.starGold} />
        <sprite scale={[0.55, 0.55, 1]}>
          <spriteMaterial map={glowTexture()} color="#ffcf7a" transparent opacity={0.7} depthWrite={false} blending={THREE.AdditiveBlending} />
        </sprite>
      </group>
    </group>
  )
}

function House({ m }) {
  const roof = useMemo(() => {
    const s = new THREE.Shape()
    s.moveTo(-0.32, 0)
    s.lineTo(0.32, 0)
    s.lineTo(0, 0.27)
    s.closePath()
    const g = new THREE.ExtrudeGeometry(s, {
      depth: 0.5,
      bevelEnabled: true,
      bevelSize: 0.018,
      bevelThickness: 0.018,
      bevelSegments: 3,
    })
    g.translate(0, 0, -0.25)
    return g
  }, [])
  const glowWin = (p, s = 0.32) => (
    <sprite position={p} scale={[s, s, 1]}>
      <spriteMaterial map={glowTexture()} color="#ffae55" transparent opacity={0.65} depthWrite={false} blending={THREE.AdditiveBlending} />
    </sprite>
  )
  return (
    <group position={[0.56, groundY(0.56, 0.12) - 0.03, 0.12]} rotation={[0, -0.5, 0]}>
      <mesh material={m.wall} position={[0, 0.18, 0]}>
        <boxGeometry args={[0.5, 0.36, 0.4]} />
      </mesh>
      <mesh geometry={roof} material={m.snow} position={[0, 0.36, 0]} />
      <mesh material={m.wall} position={[0.14, 0.52, -0.06]}>
        <boxGeometry args={[0.08, 0.17, 0.08]} />
      </mesh>
      <mesh material={m.snow} position={[0.14, 0.61, -0.06]}>
        <boxGeometry args={[0.1, 0.025, 0.1]} />
      </mesh>
      {[-0.14, 0.14].map((x) => (
        <mesh key={x} material={m.window} position={[x, 0.22, 0.201]}>
          <planeGeometry args={[0.085, 0.1]} />
        </mesh>
      ))}
      <mesh material={m.door} position={[0, 0.09, 0.201]}>
        <planeGeometry args={[0.09, 0.17]} />
      </mesh>
      <mesh material={m.window} position={[0.251, 0.2, 0]} rotation={[0, Math.PI / 2, 0]}>
        <planeGeometry args={[0.1, 0.1]} />
      </mesh>
      {glowWin([-0.14, 0.22, 0.24])}
      {glowWin([0.14, 0.22, 0.24])}
      {glowWin([0.29, 0.2, 0], 0.26)}
      <pointLight position={[0, 0.25, 0.4]} color="#ffad5a" intensity={1.4} distance={1.6} decay={2} />
    </group>
  )
}

export function Present({ position, size = 0.15, color = '#9d1725', ribbon, lidRef, lidGroup = false }) {
  const mat = useMemo(
    () => new THREE.MeshPhysicalMaterial({ color, roughness: 0.4, clearcoat: 0.6, clearcoatRoughness: 0.3 }),
    [color],
  )
  const rib = useMemo(
    () => new THREE.MeshStandardMaterial({ color: ribbon ?? (color === '#D8B477' ? '#9d1725' : '#D8B477'), metalness: 0.6, roughness: 0.3 }),
    [color, ribbon],
  )
  const h = size * 0.82
  const lidH = size * 0.2
  const lid = (
    <group>
      <mesh material={mat} position={[0, lidH / 2, 0]}>
        <boxGeometry args={[size * 1.08, lidH, size * 1.08]} />
      </mesh>
      <mesh material={rib} position={[0, lidH / 2, 0]}>
        <boxGeometry args={[size * 0.22, lidH * 1.04, size * 1.1]} />
      </mesh>
      <mesh material={rib} position={[0, lidH / 2, 0]}>
        <boxGeometry args={[size * 1.1, lidH * 1.04, size * 0.22]} />
      </mesh>
      {[-1, 1].map((d) => (
        <mesh key={d} material={rib} position={[d * size * 0.16, lidH + size * 0.1, 0]} rotation={[0, 0, d * 0.7]}>
          <torusGeometry args={[size * 0.13, size * 0.04, 8, 20]} />
        </mesh>
      ))}
    </group>
  )
  return (
    <group position={position}>
      <mesh material={mat} position={[0, h / 2, 0]}>
        <boxGeometry args={[size, h, size]} />
      </mesh>
      <mesh material={rib} position={[0, h / 2, 0]}>
        <boxGeometry args={[size * 0.2, h * 1.01, size * 1.02]} />
      </mesh>
      <mesh material={rib} position={[0, h / 2, 0]}>
        <boxGeometry args={[size * 1.02, h * 1.01, size * 0.2]} />
      </mesh>
      {lidGroup ? (
        <group ref={lidRef} position={[0, h, -size * 0.54]}>
          <group position={[0, 0, size * 0.54]}>{lid}</group>
        </group>
      ) : (
        <group position={[0, h, 0]}>{lid}</group>
      )}
    </group>
  )
}

function FloatingStars({ m }) {
  const g = useMemo(() => {
    const geo = new THREE.ExtrudeGeometry(starShape(0.07, 0.03), {
      depth: 0.018,
      bevelEnabled: true,
      bevelSize: 0.008,
      bevelThickness: 0.008,
      bevelSegments: 2,
    })
    geo.center()
    return geo
  }, [])
  const stars = [
    [0.78, 0.42, -0.35, 0],
    [-0.95, 0.62, 0.3, 1.7],
    [0.3, 0.95, 0.55, 3.1],
    [0.05, 0.25, 1.05, 4.4],
  ]
  const refs = useRef([])
  useFrame(({ clock }) => {
    const t = clock.elapsedTime
    refs.current.forEach((r, i) => {
      if (!r) return
      r.rotation.y = t * 0.7 + i
      r.position.y = stars[i][1] + Math.sin(t * 0.9 + stars[i][3]) * 0.06
    })
  })
  return stars.map(([x, y, z], i) => (
    <group key={i} ref={(el) => (refs.current[i] = el)} position={[x, y, z]}>
      <mesh geometry={g} material={m.starGold} />
      <sprite scale={[0.36, 0.36, 1]}>
        <spriteMaterial map={glowTexture()} color="#ffcf7a" transparent opacity={0.55} depthWrite={false} blending={THREE.AdditiveBlending} />
      </sprite>
    </group>
  ))
}

/** Snow inside the glass. Fast scrolling "shakes" the globe into a swirl. */
function InnerSnow() {
  const count = isMobile() ? 160 : 300
  const { geo, vel } = useMemo(() => {
    const r = rng(11)
    const p = new Float32Array(count * 3)
    const vel = new Float32Array(count)
    for (let i = 0; i < count; i++) {
      const a = r() * Math.PI * 2
      const rad = Math.sqrt(r()) * 1.25
      const x = Math.cos(a) * rad
      const z = Math.sin(a) * rad
      const top = Math.sqrt(Math.max(0, 1.5 * 1.5 - rad * rad))
      p.set([x, groundY(x, z) + r() * (top - groundY(x, z)), z], i * 3)
      vel[i] = 0.07 + r() * 0.12
    }
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(p, 3))
    return { geo, vel }
  }, [count])

  useFrame(({ clock }, dt) => {
    dt = Math.min(dt, 0.05)
    const t = clock.elapsedTime
    const p = geo.attributes.position.array
    const shake = scroll.shake
    const w = shake * 2.6 * dt
    const cw = Math.cos(w)
    const sw = Math.sin(w)
    for (let i = 0; i < count; i++) {
      const ix = i * 3
      let x = p[ix]
      let y = p[ix + 1]
      let z = p[ix + 2]
      const nx = x * cw - z * sw
      z = x * sw + z * cw
      x = nx
      y += (-vel[i] + shake * 0.55 * Math.sin(t * 2.4 + i)) * dt
      x += Math.sin(t * 0.7 + i) * 0.02 * dt
      const rad = Math.hypot(x, z)
      if (rad > 1.3) {
        x *= 1.3 / rad
        z *= 1.3 / rad
      }
      const top = Math.sqrt(Math.max(0.01, 1.5 * 1.5 - x * x - z * z))
      if (y < groundY(x, z)) y = top * 0.96
      if (y > top) y = top
      p[ix] = x
      p[ix + 1] = y
      p[ix + 2] = z
    }
    geo.attributes.position.needsUpdate = true
  })

  return (
    <points geometry={geo}>
      <pointsMaterial map={dotTexture()} size={0.035} color="#fff7ee" transparent opacity={0.95} depthWrite={false} />
    </points>
  )
}

function RevealGift() {
  const lid = useRef()
  const burst = useRef()
  const beam = useRef()
  const sparks = useRef()
  const pos = [0.12, groundY(0.12, 0.66) - 0.01, 0.66]
  useFrame(({ clock }) => {
    const r = easeOut(seg(scroll.ks, 6.5, 6.95))
    if (lid.current) {
      lid.current.rotation.x = -r * 2.0
      lid.current.position.y = 0.82 * 0.22 + r * 0.05
    }
    const pulse = 1 + Math.sin(clock.elapsedTime * 3) * 0.06
    if (burst.current) {
      burst.current.scale.setScalar(0.01 + r * 1.6 * pulse)
      burst.current.material.opacity = r * 0.9
    }
    if (beam.current) {
      beam.current.scale.set(0.45 * r + 0.001, 2.1 * r + 0.001, 1)
      beam.current.material.opacity = r * 0.75
    }
    if (sparks.current) sparks.current.scale.setScalar(Math.max(0.001, r))
  })
  return (
    <group position={pos}>
      <Present size={0.22} color="#9d1725" lidGroup lidRef={lid} />
      <sprite ref={burst} position={[0, 0.26, 0]}>
        <spriteMaterial map={glowTexture()} color="#ffd58a" transparent opacity={0} depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} />
      </sprite>
      <sprite ref={beam} position={[0, 0.85, 0]}>
        <spriteMaterial map={glowTexture()} color="#ffe2a8" transparent opacity={0} depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} />
      </sprite>
      <group ref={sparks} position={[0, 0.6, 0]}>
        <Sparkles count={36} scale={[0.45, 0.9, 0.45]} size={2.6} speed={0.7} color="#ffd98a" noise={0.4} />
      </group>
    </group>
  )
}

export default function SnowGlobe() {
  const m = useMaterials()
  const group = useRef()
  const width = useThree((st) => st.size.width)
  const presents = useMemo(
    () =>
      [
        [-0.78, 0.36, 0.15, '#9d1725'],
        [-0.04, 0.28, 0.12, '#D8B477'],
        [0.2, -0.5, 0.14, '#fff0d9'],
        [-0.86, -0.4, 0.12, '#D8B477'],
        [0.72, 0.55, 0.11, '#fff0d9'],
        [-0.42, 0.62, 0.1, '#D8B477'],
      ].map(([x, z, s, c]) => ({ p: [x, groundY(x, z) - 0.01, z], s, c })),
    [],
  )

  useFrame(({ clock }) => {
    const g = group.current
    if (!g) return
    const [x, y, z0, s0, ry] = keyframes(scroll.ks, width < 600 ? GLOBE_PHONE : width < 900 ? GLOBE_NARROW : GLOBE)
    // Between III→IV→V the globe swaps sides: sink it far back and shrink it
    // mid-move so it never sweeps through the match ring.
    const dip = scroll.ks > 3 && scroll.ks < 5 ? transit(scroll.ks) : 0
    const z = z0 - dip * 10
    const s = s0 * (1 - dip * 0.45)
    const t = clock.elapsedTime
    const inside = 1 - clamp(Math.abs(scroll.ks - 2) * 1.4)
    const bob = (1 - inside) * 0.06
    g.position.set(x, y + Math.sin(t * 0.8) * bob, z)
    g.scale.setScalar(s)
    g.rotation.y = ry + Math.sin(t * 0.25) * 0.08 * (1 - inside)
    g.rotation.z = Math.sin(t * 0.6) * 0.012 * (1 - inside) + scroll.shake * 0.02 * Math.sin(t * 14)
  })

  return (
    <group ref={group}>
      <Base m={m} />
      <mesh material={m.snow} position={[0, MOUND_Y, 0]} scale={[1, MOUND_H / MOUND_R, 1]}>
        <sphereGeometry args={[MOUND_R, 64, 24, 0, Math.PI * 2, 0, Math.PI / 2]} />
      </mesh>
      <Tree m={m} />
      <House m={m} />
      {presents.map((pr, i) => (
        <Present key={i} position={pr.p} size={pr.s} color={pr.c} />
      ))}
      <RevealGift />
      <FloatingStars m={m} />
      <InnerSnow />
      <sprite position={[0, -1.05, 0.2]} scale={[3.2, 1.3, 1]}>
        <spriteMaterial map={glowTexture()} color="#ffb98a" transparent opacity={0.22} depthWrite={false} blending={THREE.AdditiveBlending} />
      </sprite>
      <Glass m={m} />
    </group>
  )
}
