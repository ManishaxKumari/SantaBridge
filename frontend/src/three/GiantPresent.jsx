import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import { Sparkles } from '@react-three/drei'
import * as THREE from 'three'
import { scroll } from '../scroll.js'
import { easeInOut, easeOut, glowTexture, lerp, seg } from './util.js'

const W = 2.2
const H = 1.7

/** Chapter VI: a giant present that unwraps on scroll to reveal the invitation. */
export default function GiantPresent() {
  const root = useRef()
  const bow = useRef()
  const bands = useRef()
  const lid = useRef()
  const glow = useRef()
  const sparks = useRef()

  const m = useMemo(() => {
    const velvet = new THREE.MeshPhysicalMaterial({
      color: '#8a1220',
      roughness: 0.62,
      sheen: 1,
      sheenColor: new THREE.Color('#ff6b78'),
      sheenRoughness: 0.4,
      clearcoat: 0.15,
    })
    const satin = new THREE.MeshPhysicalMaterial({
      color: '#D8B477',
      metalness: 0.75,
      roughness: 0.28,
      clearcoat: 0.6,
      sheen: 0.5,
      sheenColor: new THREE.Color('#fff0d9'),
    })
    const inside = new THREE.MeshStandardMaterial({ color: '#2a0509', roughness: 0.9, side: THREE.BackSide })
    const hidden = new THREE.MeshBasicMaterial({ visible: false })
    return { velvet, satin, inside, body: [velvet, velvet, hidden, velvet, velvet, velvet] }
  }, [])

  useFrame(({ clock }) => {
    const k = scroll.ks
    const t = clock.elapsedTime
    const enter = easeOut(seg(k, 5.1, 5.72))
    const exit = easeInOut(seg(k, 6.28, 6.72))
    const r = root.current
    if (!r) return
    r.visible = enter > 0.001 && exit < 0.999
    if (!r.visible) return
    r.scale.setScalar(Math.max(0.001, enter * (1 - exit)))
    r.position.set(0, -0.85 - (1 - enter) * 2 - exit * 2.5 + Math.sin(t * 0.8) * 0.04, 0)
    r.rotation.y = lerp(-1.5, 0.42, enter) + Math.sin(t * 0.3) * 0.05

    const u = easeInOut(seg(k, 5.55, 5.95))
    if (bow.current) {
      bow.current.position.y = H + 0.4 + u * 2.6
      bow.current.rotation.z = u * 1.2
      bow.current.scale.setScalar(Math.max(0.001, 1 - u))
    }
    const u2 = easeInOut(seg(k, 5.7, 6.0))
    if (bands.current) {
      bands.current.scale.set(1 + u2 * 0.25, Math.max(0.001, 1 - u2), 1 + u2 * 0.25)
      bands.current.position.y = -u2 * 0.3
    }
    const l = easeInOut(seg(k, 5.82, 6.15))
    if (lid.current) {
      lid.current.position.set(0, H + l * 1.7, -W / 2 - l * 0.6)
      lid.current.rotation.x = -l * 1.0
    }
    if (glow.current) {
      glow.current.scale.setScalar(0.01 + l * 4.2)
      glow.current.material.opacity = l * 0.85
    }
    if (sparks.current) sparks.current.scale.setScalar(Math.max(0.001, l))
  })

  const loop = (side) => (
    <group position={[side * 0.36, 0.16, 0]} rotation={[0, 0, side * -0.55]}>
      <mesh material={m.satin} scale={[1, 0.62, 0.42]}>
        <torusGeometry args={[0.38, 0.1, 20, 48]} />
      </mesh>
    </group>
  )

  return (
    <group ref={root} visible={false}>
      <mesh material={m.body} position={[0, H / 2, 0]}>
        <boxGeometry args={[W, H, W]} />
      </mesh>
      <mesh material={m.inside} position={[0, H / 2, 0]}>
        <boxGeometry args={[W * 0.985, H * 0.99, W * 0.985]} />
      </mesh>
      <group ref={bands}>
        <mesh material={m.satin} position={[0, H / 2, 0]}>
          <boxGeometry args={[0.34, H * 1.005, W * 1.012]} />
        </mesh>
        <mesh material={m.satin} position={[0, H / 2, 0]}>
          <boxGeometry args={[W * 1.012, H * 1.005, 0.34]} />
        </mesh>
      </group>

      {/* Lid hinged on its back edge. */}
      <group ref={lid} position={[0, H, -W / 2]}>
        <group position={[0, 0, W / 2]}>
          <mesh material={m.velvet} position={[0, 0.19, 0]}>
            <boxGeometry args={[W * 1.07, 0.38, W * 1.07]} />
          </mesh>
          <mesh material={m.satin} position={[0, 0.19, 0]}>
            <boxGeometry args={[0.36, 0.392, W * 1.08]} />
          </mesh>
          <mesh material={m.satin} position={[0, 0.19, 0]}>
            <boxGeometry args={[W * 1.08, 0.392, 0.36]} />
          </mesh>
        </group>
      </group>

      <group ref={bow} position={[0, H + 0.4, 0]}>
        {loop(-1)}
        {loop(1)}
        <mesh material={m.satin} position={[0, 0.1, 0]}>
          <sphereGeometry args={[0.15, 24, 16]} />
        </mesh>
        {[-1, 1].map((s) => (
          <mesh key={s} material={m.satin} position={[s * 0.22, -0.12, 0.12]} rotation={[0.2, 0, s * 0.5]}>
            <boxGeometry args={[0.16, 0.5, 0.02]} />
          </mesh>
        ))}
      </group>

      <sprite ref={glow} position={[0, H + 0.2, 0]}>
        <spriteMaterial map={glowTexture()} color="#ffd38a" transparent opacity={0} depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} />
      </sprite>
      <group ref={sparks} position={[0, H + 0.9, 0]}>
        <Sparkles count={70} scale={[2, 2.2, 2]} size={4} speed={0.8} color="#ffdc9a" noise={0.6} />
      </group>
    </group>
  )
}
