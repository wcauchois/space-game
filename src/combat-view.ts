import * as THREE from 'three'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import scoutUrl from '../assets/scout.glb?url'
import { type Combat, MAX_RAIDERS } from './combat.ts'
import type { Flight } from './flight.ts'
import { RACK } from './missiles.ts'
import { createSparks, glow } from './sparks.ts'

const NEAR = 260 // metres within which raiders are drawn in detail
const MAX_BOLTS = 120
const TRAIL_STEP = 5 // metres between puffs behind a missile

// Nozzles in scout.glb's space: position, then radius.
const NOZZLES = [
  [0, 0.04, -10.8, 0.6],
  [0.25, 2.64, -0.3, 0.5],
  [1.3, -2.12, -6.2, 0.45],
  [1.53, -0.63, -4.9, 0.45],
  [-1.45, -0.78, -4.3, 0.35],
]

const spread = (size: number) => (Math.random() - 0.5) * 2 * size

function glowTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 64
  const context = canvas.getContext('2d')!
  const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32)
  gradient.addColorStop(0, '#fff')
  gradient.addColorStop(0.2, '#fff9')
  gradient.addColorStop(1, '#fff0')
  context.fillStyle = gradient
  context.fillRect(0, 0, 64, 64)
  return new THREE.CanvasTexture(canvas)
}

/** Everything seen in a fight: raiders, their shots, missiles and explosions. */
export function createCombatView(combat: Combat) {
  const object = new THREE.Group()
  const sparks = createSparks(2200)
  object.add(sparks.object)
  const map = glowTexture()
  const velocity = new THREE.Vector3()
  const place = new THREE.Vector3()
  const tint = new THREE.Color()

  function sprite(colour: number) {
    const result = new THREE.Sprite(new THREE.SpriteMaterial({ ...glow, map, color: colour }))
    result.visible = false
    return result
  }

  // Unit flame from z = 0 (nozzle) to z = -1 (tip).
  const cone = new THREE.CylinderGeometry(0, 1, 1, 12, 1, true).translate(0, 0.5, 0).rotateX(-Math.PI / 2)
  const flame = new THREE.MeshBasicMaterial({ ...glow, color: 0xff5a18, opacity: 0.75, side: THREE.DoubleSide })
  const ships = Array.from({ length: MAX_RAIDERS }, () => {
    const ship = new THREE.Group()
    ship.visible = false
    const flames = new THREE.Group()
    for (const [x, y, z, radius] of NOZZLES) {
      const mesh = new THREE.Mesh(cone, flame)
      mesh.position.set(x, y, z)
      mesh.scale.set(radius, radius, radius * 9)
      flames.add(mesh)
    }
    const light = sprite(0xff6a28)
    light.position.z = -11.5
    ship.add(flames, light)
    light.visible = true
    object.add(ship)
    return { ship, flames, light, near: null as THREE.Object3D | null, far: null as THREE.Object3D | null }
  })

  const body = new THREE.CylinderGeometry(0.15, 0.4, 3.4, 10).rotateX(Math.PI / 2)
  const casing = new THREE.MeshStandardMaterial({ color: 0xd8d4c8, roughness: 0.5, metalness: 0.3 })
  const missiles = Array.from({ length: RACK }, () => {
    const mesh = new THREE.Mesh(body, casing)
    mesh.visible = false
    const light = sprite(0x9fdcff)
    light.position.z = -2
    light.scale.setScalar(7)
    light.visible = true
    mesh.add(light)
    object.add(mesh)
    return mesh
  })
  const trails = new WeakMap<object, THREE.Vector3>()

  const bolts = new THREE.InstancedMesh(
    new THREE.CylinderGeometry(0.28, 0.28, 11, 6).rotateX(Math.PI / 2),
    new THREE.MeshBasicMaterial({ ...glow, color: 0xff4a2a }),
    MAX_BOLTS,
  )
  bolts.frustumCulled = false
  bolts.count = 0
  object.add(bolts)
  const matrix = new THREE.Matrix4()
  const turn = new THREE.Quaternion()
  const one = new THREE.Vector3(1, 1, 1)
  const ahead = new THREE.Vector3(0, 0, 1)
  const direction = new THREE.Vector3()

  return {
    object,
    async load(environment: THREE.Texture) {
      const { scene } = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(scoutUrl)
      scene.traverse((node) => {
        if (!(node instanceof THREE.Mesh)) return
        // As much fill light as the station gets, so they stand out from the clouds.
        node.material.envMap = environment
        node.material.envMapIntensity = 1.4
      })
      const near = scene.getObjectByName('Scout')!
      const far = scene.getObjectByName('Scout_far')!
      for (const view of ships) {
        view.near = near.clone()
        view.far = far.clone()
        view.ship.add(view.near, view.far)
      }
    },
    explode(at: THREE.Vector3, drift: THREE.Vector3, size: 'missile' | 'ship') {
      const big = size === 'ship'
      const still = velocity.copy(drift).multiplyScalar(0.3)
      sparks.emit(at, still, tint.set(0xfff0d0), big ? 95 : 35, 0.22)
      sparks.emit(at, still, tint.set(0xff7a28), big ? 60 : 22, 0.7)
      for (let i = 0; i < (big ? 130 : 30); i++) {
        const fire = i % 3 !== 0
        velocity.randomDirection().multiplyScalar((big ? 14 : 9) + Math.random() ** 2 * (big ? 75 : 35))
        velocity.addScaledVector(drift, 0.4)
        tint.set(fire ? (Math.random() < 0.5 ? 0xff6a1c : 0xb8330c) : 0xffe0a0)
        sparks.emit(at, velocity, tint, fire ? 5 + Math.random() * (big ? 14 : 5) : 1.2, 0.5 + Math.random() * (fire ? 0.9 : 1.8))
      }
    },
    /** Sparks off the ship's shield or hull where it was hit. */
    impact(flight: Flight, stoppedBy: 'shield' | 'hull') {
      place.randomDirection().multiplyScalar(8).add(flight.position)
      for (let i = 0; i < 12; i++) {
        velocity.set(spread(22), spread(22), spread(22)).add(flight.velocity)
        tint.set(stoppedBy === 'shield' ? 0x5ab8ff : 0xff9a40)
        sparks.emit(place, velocity, tint, 0.6 + Math.random() * 1.4, 0.2 + Math.random() * 0.4)
      }
      sparks.emit(place, flight.velocity, tint, 9, 0.18)
    },
    /** Place everything for this frame's view. Call after the camera has moved. */
    show(dt: number, seconds: number, camera: THREE.PerspectiveCamera, pixelHeight: number) {
      ships.forEach(({ ship, flames, light, near, far }, i) => {
        const raider = combat.raiders[i]
        ship.visible = raider !== undefined
        if (!raider) return
        ship.position.copy(raider.position)
        ship.quaternion.copy(raider.rotation)
        const distance = camera.position.distanceTo(raider.position)
        if (near && far) {
          near.visible = distance < NEAR
          far.visible = !near.visible
        }
        const power = 0.5 + raider.velocity.length() / 300
        const flicker = 0.9 + 0.1 * Math.sin(seconds * 53 + i * 2)
        for (const mesh of flames.children) mesh.scale.z = mesh.scale.x * 9 * power * flicker
        // Big enough to pick out from far away.
        light.scale.setScalar((5 + distance * 0.018) * power * flicker)
      })

      missiles.forEach((mesh, i) => {
        const missile = combat.missiles.missiles[i]
        mesh.visible = missile !== undefined
        if (!missile) return
        mesh.position.copy(missile.position)
        mesh.quaternion.setFromUnitVectors(ahead, missile.heading)
        let last = trails.get(missile)
        if (!last) trails.set(missile, (last = missile.position.clone()))
        const gap = direction.subVectors(missile.position, last).length()
        direction.normalize()
        for (let done = 0; done + TRAIL_STEP < gap; done += TRAIL_STEP) {
          last.addScaledVector(direction, TRAIL_STEP)
          velocity.set(spread(2), spread(2), spread(2))
          sparks.emit(last, velocity, tint.set(0x4a7fb8), 1.8 + Math.random(), 0.7 + Math.random() * 0.5)
        }
      })

      bolts.count = Math.min(combat.bolts.length, MAX_BOLTS)
      for (let i = 0; i < bolts.count; i++) {
        const bolt = combat.bolts[i]
        turn.setFromUnitVectors(ahead, direction.copy(bolt.velocity).normalize())
        bolts.setMatrixAt(i, matrix.compose(bolt.position, turn, one))
      }
      bolts.instanceMatrix.needsUpdate = true
      sparks.update(dt, (pixelHeight * camera.projectionMatrix.elements[5]) / 2)
    },
  }
}
