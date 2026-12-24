import { type Line3, Vector3 } from 'three'
import type { Cargo } from './cargo.ts'
import { firstHit, hitsShip, type Solid } from './collision.ts'
import type { Defence } from './defence.ts'
import type { Flight } from './flight.ts'
import { createMissiles } from './missiles.ts'
import { createRaider, type Raider, type Situation, updateRaider } from './raiders.ts'

// Raiders come for cargo worth at least this much, and sooner the more it is worth.
const TEMPTING = 300 // credits
const CHANCE = 1 / 70 // per second, for cargo worth 1000 credits
const REST = 75 // seconds between raids
const BIGGER_RAIDS = [800, 2500] // credits of cargo for a third and a fourth raider
export const MAX_RAIDERS = 4
const BOUNTY = 150 // credits

const SPAWN_DISTANCE = 1300
const ROOM = 30 // metres clear of rocks around each arriving raider
const OPEN_SPACE = 600 // metres from the middle of the cloudless tunnel
const SAFE_AT_DOCK = 500
const HIDDEN_IN_CLOUD = 1000 // metres from the middle of the tunnel
const OUTRUN = 2400

const BOLT_LIFE = 1.4 // seconds
const BOLT_DAMAGE = 4.5

export interface Bolt {
  position: Vector3
  velocity: Vector3
  age: number
}

interface Events {
  raid(): void
  shot(distance: number): void
  hurt(stoppedBy: 'shield' | 'hull'): void
  launched(): void
  exploded(position: Vector3, velocity: Vector3, size: 'missile' | 'ship'): void
  killed(raider: Raider): void
}

/** Pirate raids: when they come, the fight itself, and when they give up. */
export function createCombat(cargo: Cargo, defence: Defence, clearing: Line3, port: Vector3, events: Events) {
  const raiders: Raider[] = []
  const bolts: Bolt[] = []
  let rest = 20
  let notice = ''
  let noticeLeft = 0
  let active = false // until the raiders turn away
  const nose = new Vector3()
  const from = new Vector3()
  const nearest = new Vector3()
  const travel = new Vector3()
  const missiles = createMissiles({
    launched: events.launched,
    hit(raider: Raider) {
      raiders.splice(raiders.indexOf(raider), 1)
      events.exploded(raider.position, raider.velocity, 'ship')
      cargo.earn(BOUNTY)
      events.killed(raider)
      if (raiders.length === 0) {
        endRaid('Raid beaten')
      } else {
        say(`Raider destroyed. Bounty ${BOUNTY} credits`, 3)
      }
    },
    burst: (position: Vector3) => events.exploded(position, travel.set(0, 0, 0), 'missile'),
  })

  function say(text: string, seconds: number) {
    notice = text
    noticeLeft = seconds
  }

  const fromMiddle = (point: Vector3) => clearing.closestPointToPoint(point, true, nearest).distanceTo(point)

  function endRaid(text: string) {
    active = false
    rest = REST
    say(text, 5)
    for (const raider of raiders) {
      raider.state = 'flee'
      raider.course.subVectors(raider.position, port).normalize()
      raider.shots = 0
    }
  }

  /** Returns whether there was a good place for them to come from. */
  function startRaid(flight: Flight, count: number, solids: readonly Solid[]) {
    for (let attempt = 0; attempt < 300; attempt++) {
      const middle = new Vector3().randomDirection().multiplyScalar(SPAWN_DISTANCE * (1 - Math.random() * 0.25)).add(flight.position)
      if (fromMiddle(middle) > OPEN_SPACE || middle.distanceTo(port) < SAFE_AT_DOCK * 1.5) continue
      const near = solids.filter(({ position, reach }) => position.distanceTo(middle) < reach + 130)
      const places: Vector3[] = []
      for (let tries = 0; tries < 20 && places.length < count; tries++) {
        const place = new Vector3().randomDirection().multiplyScalar(90 * Math.random()).add(middle)
        const crowded =
          near.some(({ position, reach }) => position.distanceTo(place) < reach + ROOM) ||
          places.some((other) => other.distanceTo(place) < ROOM)
        if (!crowded) places.push(place)
      }
      if (places.length < count) continue
      for (const place of places) raiders.push(createRaider(place, flight.position))
      active = true
      say('Raiders incoming. Your boost is jammed', 6)
      events.raid()
      return true
    }
    return false
  }

  function threat(raider: Raider) {
    const missile = missiles.missiles.find(
      ({ target, position }) => target === raider && position.distanceTo(raider.position) < 500,
    )
    return missile ? missile.position : null
  }

  return {
    raiders: raiders as readonly Raider[],
    bolts: bolts as readonly Bolt[],
    missiles,
    get notice() {
      return notice
    },
    get active() {
      return active
    },
    startRaid,
    fire: (flight: Flight) => missiles.fire(flight),
    /** The ship was destroyed: call them off. */
    shipLost() {
      if (active) endRaid('')
      missiles.reset()
    },
    /**
     * `before` is where the ship was last frame, `eye` the camera. `busy` is true while
     * the autopilot has the ship or it is docked.
     */
    update(
      dt: number,
      flight: Flight,
      before: Vector3,
      eye: Vector3,
      busy: boolean,
      rocks: readonly Solid[],
      station: readonly Solid[],
    ) {
      const solids = [...station, ...rocks]
      noticeLeft -= dt
      if (noticeLeft <= 0) notice = ''
      defence.update(dt)

      const atDock = busy || flight.position.distanceTo(port) < SAFE_AT_DOCK
      if (active) {
        if (atDock) endRaid('The raiders keep clear of the station')
        else if (fromMiddle(flight.position) > HIDDEN_IN_CLOUD) endRaid('They lost you in the clouds')
        else if (raiders.every(({ position }) => position.distanceTo(flight.position) > OUTRUN)) {
          endRaid('You outran them')
        }
      } else if (raiders.length === 0) {
        rest -= dt
        const { value } = cargo
        const chance = Math.min(value / 1000, 2.5) * CHANCE * dt
        if (rest <= 0 && !atDock && value >= TEMPTING && Math.random() < chance) {
          startRaid(flight, 2 + BIGGER_RAIDS.filter((worth) => value >= worth).length, solids)
        }
      }

      nose.set(0, 0, 1).applyQuaternion(flight.rotation)
      missiles.lock(dt, eye, nose, flight, busy ? [] : raiders, solids)
      const shoot = (position: Vector3, velocity: Vector3) => {
        bolts.push({ position: position.clone(), velocity: velocity.clone(), age: 0 })
        events.shot(position.distanceTo(flight.position))
      }
      const situation: Situation = { flight, rocks, station, raiders, threat, shoot }
      for (let i = raiders.length - 1; i >= 0; i--) {
        const raider = raiders[i]
        updateRaider(raider, dt, situation)
        const gone = raider.position.distanceTo(flight.position) > 1500 || raider.timer < -12
        if (raider.state === 'flee' && gone) raiders.splice(i, 1)
      }
      missiles.update(dt, raiders, solids)

      travel.subVectors(flight.position, before)
      for (let i = bolts.length - 1; i >= 0; i--) {
        const bolt = bolts[i]
        bolt.age += dt
        from.copy(bolt.position)
        bolt.position.addScaledVector(bolt.velocity, dt)
        const stopped = firstHit(from, bolt.position, solids) !== null
        // In step with the ship, which moved during the same time.
        const hit = !stopped && !defence.destroyed && !busy && hitsShip(flight, from.add(travel), bolt.position)
        if (hit) events.hurt(defence.hit(BOLT_DAMAGE))
        if (hit || stopped || bolt.age > BOLT_LIFE) bolts.splice(i, 1)
      }
    },
  }
}
export type Combat = ReturnType<typeof createCombat>
