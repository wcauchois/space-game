import { Quaternion, Vector3 } from 'three'
import { firstHit, type Solid } from './collision.ts'
import type { Flight } from './flight.ts'
import type { Raider } from './raiders.ts'

export const RACK = 8
const REBUILD = 15 // seconds for one missile
const FIRE_INTERVAL = 0.4

export const LOCK_RANGE = 900
export const LOCK_CONE = 0.2 // radians from the crosshair
const LOCK_TIME = 1.5
const UNLOCK_TIME = 0.5

const TOP_SPEED = 560
const LAUNCH_SPEED = 70 // faster than the ship
const ACCELERATION = 420
const TURN_RATE = 1.9
const LIFE = 6
const FUSE = 11 // metres from the target's centre
const TUBES = [new Vector3(5.7, 2.4, 11.5), new Vector3(-5.7, 2.4, 11.5)]

export interface Missile {
  position: Vector3
  velocity: Vector3
  heading: Vector3
  target: Raider | null
  age: number
}

interface Events {
  launched(): void
  hit(raider: Raider): void
  /** It blew up without hitting its target. */
  burst(position: Vector3): void
}

const direction = new Vector3()
const offset = new Vector3()
const from = new Vector3()
const turn = new Quaternion()
const step = new Quaternion()

/** The ship's missiles: locking on, launching and flying them. */
export function createMissiles(events: Events) {
  const missiles: Missile[] = []
  let rack = RACK
  let rebuilt = 0
  let wait = 0
  let tube = 0
  let target: Raider | null = null
  let progress = 0 // 1 is locked

  const visible = (raider: Raider, eye: Vector3, nose: Vector3, cone: number) => {
    const distance = direction.subVectors(raider.position, eye).length()
    return distance < LOCK_RANGE && direction.angleTo(nose) < cone ? direction.angleTo(nose) : null
  }

  return {
    missiles: missiles as readonly Missile[],
    get rack() {
      return rack
    },
    get target() {
      return target
    },
    get progress() {
      return progress
    },
    reset() {
      rack = RACK
      rebuilt = progress = 0
      target = null
      missiles.length = 0
    },
    /** Aim along `nose` from the camera's `eye`, so that it matches the crosshair. */
    lock(dt: number, eye: Vector3, nose: Vector3, flight: Flight, raiders: readonly Raider[], solids: readonly Solid[]) {
      const inSight = (raider: Raider) => firstHit(flight.position, raider.position, solids) === null
      if (target && !raiders.includes(target)) {
        target = null
        progress = 0
      }
      if (target && visible(target, eye, nose, LOCK_CONE * 1.15) !== null && inSight(target)) {
        progress = Math.min(1, progress + dt / LOCK_TIME)
        return
      }
      progress = Math.max(0, progress - dt / UNLOCK_TIME)
      if (target && progress > 0) return
      target = null
      let best = Infinity
      for (const raider of raiders) {
        const angle = visible(raider, eye, nose, LOCK_CONE)
        if (angle === null || angle >= best || !inSight(raider)) continue
        best = angle
        target = raider
      }
    },
    /** Returns whether one was launched. */
    fire(flight: Flight) {
      if (!target || progress < 1 || rack === 0 || wait > 0) return false
      const heading = new Vector3(0, 0, 1).applyQuaternion(flight.rotation)
      missiles.push({
        position: TUBES[tube].clone().applyQuaternion(flight.rotation).add(flight.position),
        velocity: heading.clone().multiplyScalar(LAUNCH_SPEED).add(flight.velocity),
        heading,
        target,
        age: 0,
      })
      tube = 1 - tube
      rack--
      wait = FIRE_INTERVAL
      events.launched()
      return true
    },
    update(dt: number, raiders: readonly Raider[], solids: readonly Solid[]) {
      wait -= dt
      if (rack < RACK) {
        rebuilt += dt / REBUILD
        if (rebuilt >= 1) {
          rebuilt = 0
          rack++
        }
      }
      for (let i = missiles.length - 1; i >= 0; i--) {
        const missile = missiles[i]
        missile.age += dt
        if (missile.target && !raiders.includes(missile.target)) missile.target = null
        const { position, velocity, heading, target: prey } = missile
        const speed = Math.min(TOP_SPEED, velocity.length() + ACCELERATION * dt)
        if (prey) {
          // Head for where they will meet, not for where the target is now.
          const distance = offset.subVectors(prey.position, position).length()
          direction.copy(offset).addScaledVector(prey.velocity, Math.min(distance / speed, 1.5)).normalize()
          turn.setFromUnitVectors(heading, direction)
          heading.applyQuaternion(step.identity().rotateTowards(turn, TURN_RATE * dt)).normalize()
        }
        velocity.lerp(direction.copy(heading).multiplyScalar(speed), 1 - Math.exp(-6 * dt)).setLength(speed)
        from.copy(position)
        position.addScaledVector(velocity, dt)

        const wall = firstHit(from, position, solids)
        if (wall !== null) {
          position.copy(from).addScaledVector(velocity, wall / speed)
          events.burst(position)
          missiles.splice(i, 1)
          continue
        }
        if (prey) {
          // Closest approach during this step, as the two may pass each other within it.
          offset.subVectors(prey.position, from)
          direction.copy(velocity).sub(prey.velocity)
          const closest = Math.min(Math.max(offset.dot(direction) / direction.lengthSq(), 0), dt)
          if (offset.addScaledVector(direction, -closest).length() < FUSE) {
            missiles.splice(i, 1)
            events.hit(prey)
            continue
          }
        }
        if (missile.age > LIFE) {
          events.burst(position)
          missiles.splice(i, 1)
        }
      }
    },
  }
}
