import * as THREE from 'three'
import type { createAsteroids, Rock } from './asteroids.ts'
import { BELT_END } from './asteroids.ts'
import minerUrl from '../assets/b94_light.glb?url'
import { blocked, nearestPoint, raycast, type Solid } from './collision.ts'
import { avoid, type Craft, createCraft, keepOut, steer } from './craft.ts'
import { createCraftViews } from './craft-view.ts'
import type { Flight } from './flight.ts'
import type { createMining } from './mining.ts'
import { glow } from './sparks.ts'
import { STATION_POSITION } from './station.ts'

const NAMES = ['Juno', 'Moss', 'Pike']
const HOLD = 24 // tonnes
const MINING_TIME = 14 // seconds for one rock, and a little more the bigger it is
const UNLOADING = 2.5 // tonnes per second

const CRUISE = 110 // metres per second
const ACCELERATION = 45
const TURN_RATE = 0.9
const STAND_OFF = 38 // metres from a rock's surface while mining it
const BERTH = 60 // metres from the station's hull while unloading
const SPACING = 60 // metres between ships unloading side by side
const CLEARANCE = 45 // metres they like to keep from the hull otherwise
const HALF_WIDTH = 13

// They take small rocks and leave the player's surroundings alone.
const SMALLEST = 4
const LARGEST = 9
const ELBOW_ROOM = 150
const REGROW_AWAY = 900 // new rocks appear at least this far from the player

/** The nose tip, in b94_light.glb's space. */
const NOSE = new THREE.Vector3(0, -0.4, 12.3)

export interface Miner extends Craft {
  name: string
  state: 'prospecting' | 'mining' | 'hauling' | 'unloading'
  rock: Rock | null
  load: number
  /** Where the beam ends while it is on. */
  aim: THREE.Vector3
  beam: boolean
}

const spread = (size: number) => (Math.random() - 0.5) * 2 * size

/** Friendly B-94s that mine the belt and haul the ore to the station. */
export function createMiners(
  asteroids: ReturnType<typeof createAsteroids>,
  mining: ReturnType<typeof createMining>,
  cracked: (rock: Rock) => void,
) {
  const wanted = new THREE.Vector3()
  const goal = new THREE.Vector3()
  const nose = new THREE.Vector3()
  const towards = new THREE.Vector3()
  const velocity = new THREE.Vector3()
  const hull = new THREE.Vector3()
  const beltwards = new THREE.Vector3().subVectors(BELT_END, STATION_POSITION).normalize()
  const across = new THREE.Vector3(0, 1, 0).cross(beltwards).normalize()

  const miners: Miner[] = NAMES.map((name, i) => {
    const start = new THREE.Vector3().lerpVectors(STATION_POSITION, BELT_END, 0.42 + i * 0.16)
    return {
      ...createCraft(start, beltwards, 0),
      name,
      state: 'prospecting',
      rock: null,
      load: i * 8, // so that they do not all head home together
      aim: new THREE.Vector3(),
      beam: false,
    }
  })

  // Each has its own place in front of the station's hull. Worked out once that has loaded.
  const berths: { position: THREE.Vector3; hull: THREE.Vector3 }[] = []
  function findBerths(solid: Solid) {
    const inward = beltwards.clone().negate()
    const near = new THREE.Vector3()
    // Try points spreading out from the middle of the side that faces the belt.
    const tries = Array.from({ length: 400 }, (_, i) => ({ angle: i * 2.4, out: Math.sqrt(i) * 14 }))
    for (const { angle, out } of tries) {
      if (berths.length === miners.length) return
      const from = STATION_POSITION.clone().addScaledVector(beltwards, solid.reach * 1.2)
      from.addScaledVector(across, Math.cos(angle) * out)
      from.y += Math.sin(angle) * out
      const distance = raycast(solid, from, inward, solid.reach * 1.2)
      if (distance === null) continue
      const hull = from.clone().addScaledVector(inward, distance)
      const position = hull.clone().addScaledVector(beltwards, BERTH)
      if (nearestPoint(solid, position, near).distanceTo(position) < CLEARANCE) continue
      if (berths.some((other) => other.position.distanceTo(position) < SPACING)) continue
      berths.push({ position, hull })
    }
  }

  /** One of the nearest rocks that nobody is using. */
  function findRock(miner: Miner, flight: Flight) {
    const distance = (rock: Rock) => rock.position.distanceTo(miner.position)
    const choices = asteroids.rocks
      .filter(
        (rock) =>
          rock.scale > SMALLEST &&
          rock.scale < LARGEST &&
          rock.damage === 0 &&
          rock.position.distanceTo(flight.position) > ELBOW_ROOM &&
          !miners.some((other) => other.rock === rock),
      )
      .sort((a, b) => distance(a) - distance(b))
      .slice(0, 12)
    return choices[Math.floor(Math.random() * choices.length)] ?? null
  }

  function give(miner: Miner) {
    miner.rock = null
    miner.state = miner.load >= HOLD ? 'hauling' : 'prospecting'
  }

  function mine(miner: Miner, rock: Rock, dt: number, flight: Flight) {
    towards.subVectors(rock.position, nose).normalize()
    const distance = raycast(rock, nose, towards, 400)
    if (distance === null) return
    miner.beam = true
    miner.aim.copy(nose).addScaledVector(towards, distance)
    if (Math.random() < dt * 25) {
      velocity.set(spread(12), spread(12), spread(12)).addScaledVector(towards, -14)
      mining.spark(miner.aim, velocity)
    }
    rock.damage += dt / (MINING_TIME + rock.scale)
    if (rock.damage < 1) return
    cracked(rock)
    mining.crack(rock, {
      craft: miner,
      collect: () => {
        miner.load++
      },
    })
    // The belt would run out in the end if they were the only ones changing it.
    asteroids.regrow(rock.scale, flight.position, REGROW_AWAY)
    give(miner)
  }

  function update(miner: Miner, i: number, dt: number, flight: Flight, station: readonly Solid[]) {
    miner.beam = false
    nose.copy(NOSE).applyQuaternion(miner.rotation).add(miner.position)
    // The player may have cracked it first.
    if (miner.rock && !asteroids.rocks.includes(miner.rock)) give(miner)

    const berth = berths[i]
    let standOff = 0
    if (miner.state === 'hauling' || miner.state === 'unloading') {
      if (!berth) return
      goal.copy(berth.position)
    } else {
      miner.rock ??= findRock(miner, flight)
      if (!miner.rock) return
      goal.copy(miner.rock.position)
      standOff = miner.rock.scale + STAND_OFF
    }

    wanted.subVectors(goal, miner.position)
    const distance = wanted.length()
    const left = distance - standOff
    const arrived = left < 14
    if (arrived && berth && standOff === 0) wanted.subVectors(berth.hull, miner.position) // face the hull
    wanted.normalize()
    const facing = miner.forward.angleTo(wanted) < 0.12

    if (miner.state === 'prospecting' && arrived) {
      const inTheWay = asteroids.rocks.filter((rock) => rock !== miner.rock)
      if (blocked(miner.position, goal, inTheWay)) miner.rock = null
      else miner.state = 'mining'
    } else if (miner.state === 'mining' && left > 40) {
      miner.state = 'prospecting' // something knocked it away
    } else if (miner.state === 'hauling' && arrived) {
      miner.state = 'unloading'
    }
    if (miner.state === 'mining' && miner.rock && facing) mine(miner, miner.rock, dt, flight)
    if (miner.state === 'unloading' && berth && facing) {
      miner.beam = true
      miner.aim.copy(berth.hull)
      miner.load = Math.max(0, miner.load - UNLOADING * dt)
      if (miner.load === 0) miner.state = 'prospecting'
    }

    const working = miner.state === 'mining' || miner.state === 'unloading'
    if (!working) {
      avoid(miner, wanted, asteroids.rocks, 1, miner.rock ?? undefined)
      for (const other of miners) {
        if (other === miner) continue
        const gap = towards.subVectors(miner.position, other.position).length()
        if (gap > 0 && gap < 70) wanted.addScaledVector(towards, (1 - gap / 70) / gap)
      }
      for (const solid of station) {
        if (miner.position.distanceTo(solid.position) > solid.reach + CLEARANCE) continue
        nearestPoint(solid, miner.position, hull)
        const gap = towards.subVectors(miner.position, hull).length()
        if (gap > 0 && gap < CLEARANCE) wanted.addScaledVector(towards, ((1 - gap / CLEARANCE) * 3) / gap)
      }
      wanted.normalize()
    }
    // Slow down for corners as well as for the goal.
    const turning = Math.max(0.15, 1 - miner.forward.angleTo(wanted) / 1.2)
    const speed = working ? 0 : Math.min(CRUISE, Math.sqrt(Math.max(left, 0) * ACCELERATION)) * turning
    steer(miner, dt, wanted, { speed, turnRate: TURN_RATE, acceleration: ACCELERATION })
    for (const rock of asteroids.rocks) keepOut(miner, rock.position, rock.scale + 14)
    for (const other of miners) if (other !== miner) keepOut(miner, other.position, 26)
    for (const solid of station) {
      if (miner.position.distanceTo(solid.position) > solid.reach) continue
      keepOut(miner, nearestPoint(solid, miner.position, hull), HALF_WIDTH)
    }
    keepOut(miner, flight.position, 26)
    if (berths.length === 0 && station.length > 0) findBerths(station[0])
  }

  const object = new THREE.Group()
  const views = createCraftViews(NAMES.length, {
    nozzles: [
      [0, -1.85, -11.3, 0.4],
      [0.6, -2.45, -10.4, 0.3],
      [-0.6, -2.45, -10.4, 0.3],
    ],
    flame: 0x58a8ff,
    glow: 0x6fb4ff,
  })
  object.add(views.object)
  const beamGeometry = new THREE.CylinderGeometry(1, 1, 1, 8, 1, true).rotateX(Math.PI / 2).translate(0, 0, 0.5)
  const beams = miners.map(() => {
    const material = new THREE.MeshBasicMaterial({ ...glow, opacity: 0.8 })
    const beam = new THREE.Mesh(beamGeometry, material)
    object.add(beam)
    return beam
  })

  return {
    object,
    miners: miners as readonly Miner[],
    load: (environment: THREE.Texture) => views.load(minerUrl, environment),
    update(dt: number, flight: Flight, station: readonly Solid[]) {
      miners.forEach((miner, i) => update(miner, i, dt, flight, station))
    },
    show(seconds: number, camera: THREE.Camera) {
      views.show(miners, ({ velocity: { x, y, z } }) => 0.35 + Math.hypot(x, y, z) / 90, seconds, camera)
      miners.forEach((miner, i) => {
        const beam = beams[i]
        beam.visible = miner.beam
        if (!miner.beam) return
        beam.position.copy(NOSE).applyQuaternion(miner.rotation).add(miner.position)
        beam.lookAt(miner.aim)
        const width = 0.22 * (0.8 + 0.2 * Math.sin(seconds * 70 + i))
        beam.scale.set(width, width, beam.position.distanceTo(miner.aim))
        beam.material.color.set(miner.state === 'mining' ? 0xffa040 : 0x58c8ff)
      })
    },
  }
}
export type Miners = ReturnType<typeof createMiners>
