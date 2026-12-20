import { useEffect, useMemo, useRef } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Environment, Lightformer, Sparkles } from '@react-three/drei'
import * as THREE from 'three'
import { scroll } from '../scroll.js'
import { clamp, dotTexture, isMobile, keyframes, lerp, rng } from './util.js'
import SnowGlobe from './SnowGlobe.jsx'
import MatchGraph from './MatchGraph.jsx'
import FloatingGifts from './FloatingGifts.jsx'
import GiantPresent from './GiantPresent.jsx'
import IntroJourney from './IntroJourney.jsx'

/**
 * Camera per chapter: [posX, posY, posZ, targetX, targetY, targetZ, fov, responsive]
 * "responsive" = how much the shot pulls back on narrow / portrait screens.
 */
const CAM = [
  [0, 0.2, 8.2, 0, -0.05, 0, 35, 1],
  [-0.6, 0.55, 6.3, 0.9, -0.12, 0, 35, 1],
  [0.25, -0.5, 1.5, 0.05, -0.78, -0.1, 62, 0],
  [0.3, 0.35, 8.6, 0, 0, 0, 38, 1],
  [-1.0, 0.1, 11.2, -1.1, 0, 0, 38, 1],
  [1.95, 0.5, 11.4, 1.7, -0.05, 0, 38, 1],
  [0, 1.15, 8.6, 0, 0.15, 0, 36, 1],
  [0, 0.3, 6.9, 0, -0.25, 0, 35, 1],
]

/** Narrow screens: copy sits at the bottom, so frame the subject higher and centred. */
const CAM_NARROW = CAM.map((c) => [...c])
CAM_NARROW[0] = [0, -0.75, 9.0, 0, -1.3, 0, 35, 1]
CAM_NARROW[7] = [0, -0.1, 7.2, 0, -0.75, 0, 35, 1]
CAM_NARROW[1] = [1.25, -1.1, 7.6, 1.25, -1.75, 0, 35, 1]
CAM_NARROW[3] = [0.3, -1.9, 8.6, 0, -2.2, 0, 38, 1]
CAM_NARROW[4] = [0, -1.35, 11.2, 0, -1.9, 0, 38, 1]
CAM_NARROW[5] = [0.5, -1.15, 11.0, 0, -1.9, 0, 38, 1]

/** Phones: the match copy is tall, so the ring sits small in the top third. */
const CAM_PHONE = CAM_NARROW.map((c) => [...c])
CAM_PHONE[0] = [0, -0.35, 8.2, 0, -0.85, 0, 35, 1]
CAM_PHONE[4] = [0, -2.7, 12.7, 0, -3.3, 0, 38, 1]
CAM_PHONE[5] = [0.4, -2.7, 12.7, 0, -3.5, 0, 38, 1]
CAM_PHONE[6] = [0, 3.6, 10.5, 0, 2.6, 0, 36, 1]

function Rig() {
  const { camera, size } = useThree()
  const look = useMemo(() => new THREE.Vector3(), [])
  const ptr = useRef({ x: 0, y: 0, sx: 0, sy: 0 })
  const last = useRef(0)

  useEffect(() => {
    const onMove = (e) => {
      ptr.current.x = (e.clientX / window.innerWidth) * 2 - 1
      ptr.current.y = (e.clientY / window.innerHeight) * 2 - 1
    }
    window.addEventListener('pointermove', onMove)
    return () => window.removeEventListener('pointermove', onMove)
  }, [])

  useFrame((_, dt) => {
    dt = Math.min(dt, 0.05)
    // Cinematic inertia on top of Lenis smoothing.
    scroll.ks += (scroll.k - scroll.ks) * (1 - Math.exp(-dt * 4.2))
    const speed = Math.abs(scroll.ks - last.current) / Math.max(dt, 1e-3)
    last.current = scroll.ks
    const target = clamp(speed * 0.9, 0, 1.4)
    scroll.shake += (target - scroll.shake) * (1 - Math.exp(-dt * (target > scroll.shake ? 6 : 1.2)))

    const [px, py, pz, tx, ty, tz, fov, resp] = keyframes(scroll.ks, size.width < 600 ? CAM_PHONE : size.width < 900 ? CAM_NARROW : CAM)
    const p = ptr.current
    p.sx += (p.x - p.sx) * (1 - Math.exp(-dt * 2.5))
    p.sy += (p.y - p.sy) * (1 - Math.exp(-dt * 2.5))

    // Portrait screens: pull back so the globe and graph still fit.
    const aspect = size.width / size.height
    const pull = 1 + clamp(1.25 - aspect, 0, 1) * 0.75 * resp
    const dx = (px - tx) * pull
    const dy = (py - ty) * pull
    const dz = (pz - tz) * pull
    const par = 0.25 + resp * 0.25
    camera.position.set(tx + dx + p.sx * par, ty + dy - p.sy * par * 0.6, tz + dz)
    look.set(tx + p.sx * 0.05, ty, tz)
    camera.lookAt(look)
    if (Math.abs(camera.fov - fov) > 0.01) {
      camera.fov = fov
      camera.updateProjectionMatrix()
    }
  })
  return null
}

/** Snow falling around the whole scene; drifts sideways for depth parallax. */
function OuterSnow() {
  const count = isMobile() ? 700 : 1600
  const { geo, speed } = useMemo(() => {
    const r = rng(3)
    const p = new Float32Array(count * 3)
    const speed = new Float32Array(count)
    for (let i = 0; i < count; i++) {
      p.set([(r() - 0.5) * 26, (r() - 0.5) * 16, -16 + r() * 24], i * 3)
      speed[i] = 0.25 + r() * 0.55
    }
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(p, 3))
    return { geo, speed }
  }, [count])
  const mat = useRef()

  useFrame(({ clock }, dt) => {
    dt = Math.min(dt, 0.05)
    const t = clock.elapsedTime
    const a = geo.attributes.position.array
    for (let i = 0; i < count; i++) {
      const ix = i * 3
      a[ix + 1] -= speed[i] * dt
      a[ix] += Math.sin(t * 0.4 + i) * 0.12 * dt
      if (a[ix + 1] < -8) a[ix + 1] = 8
    }
    geo.attributes.position.needsUpdate = true
    // Fade the outer snow while we're inside the glass.
    if (mat.current) mat.current.opacity = lerp(0.9, 0.25, 1 - clamp(Math.abs(scroll.ks - 2) * 1.6))
  })

  return (
    <points geometry={geo}>
      <pointsMaterial ref={mat} map={dotTexture()} size={0.05} color="#fff1e2" transparent opacity={0.9} depthWrite={false} />
    </points>
  )
}

function Lights() {
  return (
    <>
      <ambientLight intensity={0.28} color="#ffd9c4" />
      <hemisphereLight args={['#ffe6cc', '#3a0710', 0.55]} />
      <directionalLight position={[-4, 6, 5]} intensity={2.2} color="#fff0d9" />
      <pointLight position={[3.5, 1.5, -2.5]} intensity={40} distance={14} color="#ff2d40" />
      <pointLight position={[-3, -2, 3]} intensity={10} distance={10} color="#d8b477" />
      <spotLight position={[0, 7, 3]} angle={0.5} penumbra={1} intensity={30} distance={16} color="#ffe2bf" />
    </>
  )
}

/** Procedural studio environment: no downloads, warm reflections on glass and gold. */
function Studio() {
  return (
    <Environment resolution={256} frames={1}>
      <color attach="background" args={['#24060c']} />
      <Lightformer form="rect" intensity={4} color="#fff0d9" position={[-3, 3.5, 4]} scale={[5, 1.4, 1]} target={[0, 0, 0]} />
      <Lightformer form="rect" intensity={2.2} color="#ff3b4c" position={[4.5, 0, -2]} scale={[2, 7, 1]} target={[0, 0, 0]} />
      <Lightformer form="ring" intensity={3} color="#d8b477" position={[0, 4.5, -4]} scale={3} target={[0, 0, 0]} />
      <Lightformer form="rect" intensity={1.4} color="#ffd9a0" position={[0, -3, 3.5]} scale={[7, 1, 1]} target={[0, 0, 0]} />
      <Lightformer form="circle" intensity={2} color="#ffffff" position={[2.5, 2.5, 5]} scale={1.2} target={[0, 0, 0]} />
    </Environment>
  )
}

function CanvasFallback({ onFailure }) {
  useEffect(() => { onFailure?.(new Error('WebGL is unavailable in this browser.')) }, [onFailure])
  return <div className="scene-fallback" aria-hidden="true" />
}

export default function Experience({ onReady, introActive = false, introController, onIntroSceneReady, onError }) {
  return (
    <Canvas
      dpr={[1, 1.75]}
      gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
      camera={{ fov: introActive ? 42 : 35, position: [0, 0.2, introActive ? 14 : 8.2], near: 0.05, far: 80 }}
      fallback={<CanvasFallback onFailure={onError} />}
      onCreated={({ gl }) => {
        gl.toneMapping = THREE.ACESFilmicToneMapping
        gl.toneMappingExposure = 1.08
        gl.setClearColor(0x000000, 0)
        onReady?.()
      }}
    >
      {introActive ? (
        <IntroJourney controllerRef={introController} onReady={onIntroSceneReady} onError={onError} />
      ) : (
        <>
          <Rig />
          <Lights />
          <Studio />
          <SnowGlobe />
          <FloatingGifts />
          <MatchGraph />
          <GiantPresent />
          <OuterSnow />
          <Sparkles count={isMobile() ? 40 : 90} scale={[14, 8, 8]} size={2.2} speed={0.25} color="#e9c98f" opacity={0.6} />
        </>
      )}
    </Canvas>
  )
}
