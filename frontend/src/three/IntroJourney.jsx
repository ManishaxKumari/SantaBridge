import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'

const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v))
const smooth = (a, b, value) => {
  const x = clamp((value - a) / (b - a))
  return x * x * (3 - 2 * x)
}

const journey = new THREE.CatmullRomCurve3([
  new THREE.Vector3(-3.2, -2.1, -22),
  new THREE.Vector3(-2.8, -1.25, -15),
  new THREE.Vector3(-1.7, -0.1, -8),
  new THREE.Vector3(-0.1, 0.9, -1.5),
  new THREE.Vector3(1.8, 0.35, 5),
  new THREE.Vector3(2.9, -0.8, 12),
  new THREE.Vector3(3.2, -2.2, 21),
], false, 'centripetal', 0.5)

function ribbonGeometry(curve) {
  const positions = []
  const uvs = []
  const indices = []
  const steps = 180
  for (let i = 0; i <= steps; i++) {
    const t = i / steps
    const point = curve.getPointAt(t)
    const tangent = curve.getTangentAt(t)
    const across = new THREE.Vector3(tangent.z, 0, -tangent.x).normalize()
    const edge = across.multiplyScalar(0.82)
    positions.push(point.x - edge.x, point.y - edge.y - 0.1, point.z - edge.z)
    positions.push(point.x + edge.x, point.y + edge.y - 0.1, point.z + edge.z)
    uvs.push(0, t * 9, 1, t * 9)
    if (i < steps) {
      const at = i * 2
      indices.push(at, at + 1, at + 2, at + 1, at + 3, at + 2)
    }
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  return geometry
}

function offsetCurve(curve, side) {
  const points = []
  for (let i = 0; i <= 100; i++) {
    const point = curve.getPointAt(i / 100)
    const tangent = curve.getTangentAt(i / 100)
    const across = new THREE.Vector3(tangent.z, 0, -tangent.x).normalize().multiplyScalar(side * 0.82)
    points.push(new THREE.Vector3(point.x + across.x, point.y + 0.2, point.z + across.z))
  }
  return new THREE.CatmullRomCurve3(points)
}

function makeStars() {
  let seed = 8128
  const random = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296)
  const positions = new Float32Array(480 * 3)
  for (let i = 0; i < 480; i++) {
    positions[i * 3] = (random() - 0.5) * 32
    positions[i * 3 + 1] = (random() - 0.5) * 19
    positions[i * 3 + 2] = -26 + random() * 40
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  return geometry
}

export default function IntroJourney({ controllerRef, onReady, onError }) {
  const sleighRef = useRef()
  const deckMaterial = useRef()
  const railMaterial = useRef([])
  const lightMaterial = useRef([])
  const sleighMaterial = useRef()
  const starMaterial = useRef()
  const trailMaterial = useRef()
  const trailGeometry = useRef()
  const trail = useRef([])
  const clock = useRef(0)
  const { camera } = useThree()
  const [texture, setTexture] = useState(null)
  const geometry = useMemo(() => ribbonGeometry(journey), [])
  const rails = useMemo(() => [offsetCurve(journey, -1), offsetCurve(journey, 1)], [])
  const stars = useMemo(() => makeStars(), [])
  const trailPositions = useMemo(() => new Float32Array(150 * 3), [])
  const railGeometry = useMemo(() => rails.map((rail) => new THREE.TubeGeometry(rail, 140, 0.055, 8, false)), [rails])
  const lightPoints = useMemo(() => Array.from({ length: 55 }, (_, i) => {
    const t = 0.04 + (i / 54) * 0.92
    const point = journey.getPointAt(t)
    const tangent = journey.getTangentAt(t)
    const across = new THREE.Vector3(tangent.z, 0, -tangent.x).normalize()
    return point.clone().addScaledVector(across, i % 2 ? -0.76 : 0.76).add(new THREE.Vector3(0, 0.24, 0))
  }), [])

  useEffect(() => {
    let live = true
    const request = new THREE.TextureLoader().load('/brand/santa-sleigh.png', (loaded) => {
      loaded.colorSpace = THREE.SRGBColorSpace
      loaded.anisotropy = 4
      if (!live) return loaded.dispose()
      setTexture(loaded)
      onReady?.()
    }, undefined, () => live && onError?.(new Error('The Santa journey artwork could not be loaded.')))
    return () => {
      live = false
      request.dispose()
    }
  }, [onError, onReady])

  useEffect(() => {
    camera.position.set(0, 0.15, 14)
    camera.lookAt(0, 0, -2)
    camera.near = 0.1
    camera.far = 80
    camera.updateProjectionMatrix()
  }, [camera])

  useEffect(() => () => {
    geometry.dispose()
    stars.dispose()
    railGeometry.forEach((item) => item.dispose())
    trailGeometry.current?.dispose()
  }, [geometry, railGeometry, stars])

  useFrame((_, dt) => {
    const time = controllerRef.current?.progress ?? 0
    const emergence = smooth(0.02, 0.48, time) * (1 - smooth(1.55, 2, time))
    const travel = smooth(0.2, 1.18, time)
    const inJourney = time >= 0.2 && time <= 1.22

    if (deckMaterial.current) deckMaterial.current.opacity = emergence * 0.92
    railMaterial.current.forEach((material) => { if (material) material.opacity = emergence })
    lightMaterial.current.forEach((material, index) => {
      if (!material) return
      const ignition = smooth(0.04 + index * 0.007, 0.18 + index * 0.007, time)
      material.opacity = ignition * (1 - smooth(1.52, 1.98, time)) * (0.76 + Math.sin(time * 5 + index) * 0.16)
    })
    if (starMaterial.current) starMaterial.current.opacity = smooth(0.04, 0.48, time) * (1 - smooth(1.5, 1.98, time)) * 0.84

    if (sleighRef.current) {
      const point = journey.getPointAt(clamp(travel))
      const tangent = journey.getTangentAt(clamp(travel))
      const journeyOpacity = smooth(0.18, 0.28, time) * (1 - smooth(1.1, 1.25, time))
      sleighRef.current.position.copy(point)
      sleighRef.current.position.y += Math.sin(time * 11) * 0.08 * journeyOpacity
      sleighRef.current.rotation.set(0, -Math.atan2(tangent.x, tangent.z) * 0.28, Math.atan2(tangent.y, Math.abs(tangent.z)) * 0.35)
      const scale = 0.72 + smooth(0, 1, travel) * 0.46
      sleighRef.current.scale.setScalar(scale)
      if (sleighMaterial.current) sleighMaterial.current.opacity = journeyOpacity
    }

    if (inJourney && time - clock.current > 0.038) {
      clock.current = time
      const at = journey.getPointAt(clamp(travel))
      trail.current.push({ point: at.clone(), age: 0 })
    }
    trail.current.forEach((particle) => { particle.age += dt })
    trail.current = trail.current.filter((particle) => particle.age < 1.55).slice(-150)
    for (let i = 0; i < 150; i++) {
      const particle = trail.current[i]
      const point = particle?.point
      trailPositions[i * 3] = point?.x ?? 0
      trailPositions[i * 3 + 1] = point?.y ?? -100
      trailPositions[i * 3 + 2] = point?.z ?? 0
    }
    if (trailGeometry.current) trailGeometry.current.attributes.position.needsUpdate = true
    if (trailMaterial.current) {
      const linger = time < 1.25 ? 1 : 1 - smooth(1.25, 1.88, time)
      trailMaterial.current.opacity = linger * (trail.current.length / 150) * 0.96
    }
  })

  return (
    <group>
      <ambientLight intensity={0.38} color="#ffe9d0" />
      <pointLight position={[0, 3, 4]} intensity={95} distance={32} color="#d4af6a" />
      <pointLight position={[-5, -1, -1]} intensity={45} distance={24} color="#9f1829" />
      <points geometry={stars}>
        <pointsMaterial ref={starMaterial} color="#f8dfad" size={0.055} transparent opacity={0} depthWrite={false} sizeAttenuation />
      </points>
      <mesh geometry={geometry}>
        <meshStandardMaterial ref={deckMaterial} color="#350b13" metalness={0.6} roughness={0.38} transparent opacity={0} side={THREE.DoubleSide} />
      </mesh>
      {railGeometry.map((item, index) => (
        <mesh key={index} geometry={item}>
          <meshStandardMaterial ref={(material) => { railMaterial.current[index] = material }} color="#d4af6a" emissive="#8e5d22" emissiveIntensity={1.35} metalness={0.9} roughness={0.2} transparent opacity={0} />
        </mesh>
      ))}
      {lightPoints.map((point, index) => (
        <mesh key={index} position={point} scale={0.035 + (index % 3) * 0.005}>
          <sphereGeometry args={[1, 10, 8]} />
          <meshBasicMaterial ref={(material) => { lightMaterial.current[index] = material }} color="#ffe4a8" transparent opacity={0} toneMapped={false} />
        </mesh>
      ))}
      <points>
        <bufferGeometry ref={trailGeometry}>
          <bufferAttribute attach="attributes-position" args={[trailPositions, 3]} />
        </bufferGeometry>
        <pointsMaterial ref={trailMaterial} color="#ffe4a8" size={0.13} transparent opacity={0} depthWrite={false} sizeAttenuation />
      </points>
      {texture && <group ref={sleighRef}>
        <mesh>
          <planeGeometry args={[7, 4]} />
          <meshBasicMaterial ref={sleighMaterial} map={texture} transparent alphaTest={0.035} depthWrite={false} toneMapped={false} opacity={0} side={THREE.DoubleSide} />
        </mesh>
      </group>}
    </group>
  )
}
