import * as THREE from 'three'
import type { createAsteroids, Rock } from './asteroids.ts'
import { type Cargo, type Ore, ORES } from './cargo.ts'
import { nearestPoint, raycast, type Solid } from './collision.ts'
import type { Craft } from './craft.ts'
import type { Flight } from './flight.ts'
import { createSparks, glow } from './sparks.ts'

const RANGE = 220 // metres from the ship
const AIM_HELP = 0.04 // how far off the crosshair a rock may be, in metres per metre
const MUZZLES = [new THREE.Vector3(5.7, 2.4, 10.6), new THREE.Vector3(-5.7, 2.4, 10.6)] // barrel tips

const MAX_NUGGETS = 300
const PULL_SPEED = 45
const COLLECT_RANGE = 13

const SPARKS = 700

interface Events {
  cracked(rock: Rock): void
  collected(ore: Ore): void
}

/** A ship other than the player's that is collecting ore. */
interface Collector {
  craft: Craft
  collect(): void
}

interface Nugget {
  owner?: Collector // nobody else can take it
  ore: Ore
  position: THREE.Vector3
  velocity: THREE.Vector3
  spin: THREE.Vector3
}

export interface Target {
  rock: Rock
  distance: number
}

const spread = (size: number) => (Math.random() - 0.5) * 2 * size

function createNuggetMesh() {
  const material = new THREE.MeshStandardMaterial({ roughness: 0.3, metalness: 0.4, flatShading: true })
  // Glow in their own colour, so they can be found against dark rock.
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <emissivemap_fragment>',
      '#include <emissivemap_fragment>\ntotalEmissiveRadiance += vColor.rgb * 0.7;',
    )
  }
  const mesh = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1.4, 0), material, MAX_NUGGETS)
  mesh.setColorAt(0, new THREE.Color())
  mesh.count = 0
  mesh.frustumCulled = false
  return mesh
}

/** The mining beam, the ore it frees, and pulling that ore into the hold. */
export function createMining(asteroids: ReturnType<typeof createAsteroids>, cargo: Cargo, events: Events) {
  const object = new THREE.Group()
  const sparks = createSparks(SPARKS)
  const nuggetMesh = createNuggetMesh()
  const beamGeometry = new THREE.CylinderGeometry(1, 1, 1, 8, 1, true).rotateX(Math.PI / 2).translate(0, 0, 0.5)
  const beams = MUZZLES.flatMap((muzzle) =>
    [
      { width: 0.55, colour: 0xff5a14, opacity: 0.45 },
      { width: 0.16, colour: 0xfff0c8, opacity: 1 },
    ].map(({ width, colour, opacity }) => {
      const mesh = new THREE.Mesh(beamGeometry, new THREE.MeshBasicMaterial({ ...glow, color: colour, opacity }))
      mesh.visible = false
      object.add(mesh)
      return { mesh, muzzle, width }
    }),
  )
  object.add(sparks.object, nuggetMesh)

  const nuggets: Nugget[] = []
  const nose = new THREE.Vector3()
  const sight = new THREE.Vector3() // beside the ship, in line with the camera and the crosshair
  const toRock = new THREE.Vector3()
  const aim = new THREE.Vector3()
  const velocity = new THREE.Vector3()
  const matrix = new THREE.Matrix4()
  const turn = new THREE.Quaternion()
  const angles = new THREE.Euler()
  const one = new THREE.Vector3(1, 1, 1)
  const tint = new THREE.Color()
  let target: Target | null = null
  let firing = false
  let clock = 0
  let sparkDebt = 0

  /** Find the nearest rock under the crosshair, and leave the point to hit in `aim`. */
  function findTarget(flight: Flight, obstacles: readonly Solid[]): Target | null {
    let best: Rock | null = null
    let bestAhead = Infinity
    for (const rock of asteroids.rocks) {
      toRock.subVectors(rock.position, sight)
      const ahead = toRock.dot(nose)
      if (ahead <= 0 || ahead - rock.reach > RANGE || ahead - rock.scale >= bestAhead) continue
      const miss = Math.sqrt(Math.max(toRock.lengthSq() - ahead * ahead, 0))
      if (miss > rock.scale * 0.8 + ahead * AIM_HELP) continue
      best = rock
      bestAhead = ahead - rock.scale
    }
    if (!best) return null
    const straight = raycast(best, sight, nose, RANGE)
    if (straight !== null) {
      aim.copy(sight).addScaledVector(nose, straight)
    } else {
      // The crosshair is slightly off it: bend the beam to the nearest part.
      const ahead = toRock.subVectors(best.position, sight).dot(nose)
      nearestPoint(best, aim.copy(sight).addScaledVector(nose, ahead), aim)
    }
    const distance = aim.distanceTo(flight.position)
    if (distance > RANGE) return null
    toRock.subVectors(aim, flight.position).normalize()
    if (obstacles.some((solid) => raycast(solid, flight.position, toRock, distance) !== null)) return null
    return { rock: best, distance }
  }

  function burst(rock: Rock) {
    for (let i = 0; i < 70; i++) {
      velocity.set(spread(1), spread(1), spread(1)).multiplyScalar(6 + rock.scale * 1.3)
      const hot = i % 3 === 0
      tint.set(hot ? 0xffb060 : 0x5a4030)
      const metres = hot ? 1 + rock.scale * 0.06 : 3 + rock.scale * 0.5
      sparks.emit(rock.position, velocity.add(rock.loose.velocity), tint, metres, 0.8 + Math.random() * 1.4)
    }
  }

  function release(ore: Ore, count: number, from: THREE.Vector3, drift: THREE.Vector3, size: number, owner?: Collector) {
    for (let i = 0; i < count; i++) {
      if (nuggets.length >= MAX_NUGGETS) nuggets.shift()
      nuggets.push({
        ore,
        owner,
        position: new THREE.Vector3(spread(0.6), spread(0.6), spread(0.6)).multiplyScalar(size).add(from),
        velocity: new THREE.Vector3(spread(9), spread(9), spread(9)).add(drift),
        spin: new THREE.Vector3(spread(2), spread(2), spread(2)),
      })
    }
  }

  function crack(rock: Rock, owner?: Collector) {
    burst(rock)
    release(rock.ore, asteroids.crack(rock), rock.position, rock.loose.velocity, rock.scale, owner)
  }

  function moveNuggets(dt: number, flight: Flight, pulling: boolean) {
    for (let i = nuggets.length - 1; i >= 0; i--) {
      const { ore, position, velocity: drift, owner } = nuggets[i]
      if (owner) {
        const { craft } = owner
        velocity.subVectors(craft.position, position).setLength(PULL_SPEED).add(craft.velocity)
        drift.lerp(velocity, 1 - Math.exp(-2 * dt))
        position.addScaledVector(drift, dt)
        if (position.distanceTo(craft.position) < COLLECT_RANGE) {
          owner.collect()
          nuggets.splice(i, 1)
        }
        continue
      }
      const distance = position.distanceTo(flight.position)
      if (pulling && !cargo.full && distance < cargo.strength('pull')) {
        // Relative to the ship, so ore keeps up with it.
        velocity.subVectors(flight.position, position).setLength(PULL_SPEED).add(flight.velocity)
        drift.lerp(velocity, 1 - Math.exp(-3 * dt))
      } else {
        drift.multiplyScalar(Math.exp(-0.6 * dt))
      }
      position.addScaledVector(drift, dt)
      if (pulling && distance < COLLECT_RANGE && !cargo.full) {
        cargo.add(ore)
        events.collected(ore)
        nuggets.splice(i, 1)
      }
    }
  }

  return {
    object,
    release,
    crack,
    /** One spark, where a beam meets rock. */
    spark: (at: THREE.Vector3, drift: THREE.Vector3) => sparks.emit(at, drift, tint.set(0xff9a40), 0.8, 0.5),
    get target() {
      return target
    },
    get firing() {
      return firing
    },
    /** `active` is false while the autopilot has the ship. */
    update(dt: number, flight: Flight, wantsToFire: boolean, active: boolean, camera: THREE.Vector3, obstacles: readonly Solid[]) {
      clock += dt
      nose.set(0, 0, 1).applyQuaternion(flight.rotation)
      sight.copy(camera).addScaledVector(nose, toRock.subVectors(flight.position, camera).dot(nose))
      target = active ? findTarget(flight, obstacles) : null
      firing = active && wantsToFire
      if (!target) aim.copy(sight).addScaledVector(nose, RANGE)
      if (firing && target) {
        const { rock } = target
        sparkDebt += dt * 90
        for (; sparkDebt > 1; sparkDebt--) {
          velocity.set(spread(14), spread(14), spread(14)).addScaledVector(nose, -10 - Math.random() * 14)
          sparks.emit(aim, velocity, tint.set(0xff9a40), 0.5 + Math.random() * 0.7, 0.3 + Math.random() * 0.6)
        }
        rock.damage += (dt / rock.toughness) * cargo.strength('beam')
        if (rock.damage >= 1) {
          crack(rock)
          events.cracked(rock)
          target = null
        }
      }
      moveNuggets(dt, flight, active)
    },
    /** Place everything for this frame's view. Call after the camera has moved. */
    show(dt: number, camera: THREE.PerspectiveCamera, ship: THREE.Object3D, pixelHeight: number) {
      sparks.update(dt, (pixelHeight * camera.projectionMatrix.elements[5]) / 2)
      for (const { mesh, muzzle, width } of beams) {
        mesh.visible = firing
        if (!firing) continue
        mesh.position.copy(muzzle).applyQuaternion(ship.quaternion).add(ship.position)
        mesh.lookAt(aim)
        const flicker = width * (0.85 + 0.15 * Math.sin(clock * 70))
        mesh.scale.set(flicker, flicker, mesh.position.distanceTo(aim))
      }
      asteroids.heat(aim, camera, firing && target ? 0.3 + 0.7 * target.rock.damage : 0)
      nuggetMesh.count = nuggets.length
      nuggets.forEach(({ ore, position, spin }, i) => {
        turn.setFromEuler(angles.set(spin.x * clock, spin.y * clock, spin.z * clock))
        nuggetMesh.setMatrixAt(i, matrix.compose(position, turn, one))
        nuggetMesh.setColorAt(i, tint.set(ORES[ore].colour))
      })
      nuggetMesh.instanceMatrix.needsUpdate = true
      nuggetMesh.instanceColor!.needsUpdate = true
    },
  }
}
