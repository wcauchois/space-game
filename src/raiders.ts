import { MathUtils, Matrix4, Quaternion, Vector3 } from 'three'
import { blocked, type Solid } from './collision.ts'
import type { Flight } from './flight.ts'

// Metres per second (squared), radians per second.
const CRUISE = 170
const CHASE = 420
const SLOWEST = 100
const ACCELERATION = 130
const TURN_RATE = 1.4
const DODGE_TURN_RATE = 2.6

export const BOLT_SPEED = 480
const GUN_RANGE = 420
const GUN_CONE = 0.1 // radians between the nose and where the shot has to go
const GUN_SPREAD = 0.018
const BURST = 6
const BURST_INTERVAL = 0.11
const BREAK_OFF_AT = 130 // metres from the target, to end an attack run
const COVER_RANGE = 420
const COVER_SIZE = 14 // smallest rock to hide behind

/** The gun in scout.glb's space: the front end of the lower boom. */
const MUZZLE = new Vector3(0.15, -1.9, 10)

type State = 'arrive' | 'attack' | 'break' | 'circle' | 'dodge' | 'flee'

export interface Raider {
  position: Vector3
  velocity: Vector3
  rotation: Quaternion
  forward: Vector3
  up: Vector3
  state: State
  timer: number // seconds left in this state
  course: Vector3 // direction to fly in states that do not follow the target
  shots: number // left in this burst
  reload: number // seconds until the next shot
  clearView: boolean
  lookAgain: number // seconds until `clearView` is checked again
}

/** What a raider reacts to. */
export interface Situation {
  flight: Flight
  rocks: readonly Solid[]
  station: readonly Solid[]
  raiders: readonly Raider[]
  /** Something has locked on to this raider, or is flying at it. */
  threat(raider: Raider): Vector3 | null
  shoot(from: Vector3, velocity: Vector3): void
}

const between = (low: number, high: number) => low + Math.random() * (high - low)
const randomDirection = (result: Vector3) => result.randomDirection()

const toTarget = new Vector3()
const aim = new Vector3()
const wanted = new Vector3()
const side = new Vector3()
const lean = new Vector3()
const point = new Vector3()
const shot = new Vector3()
const muzzle = new Vector3()
const oldForward = new Vector3()
const matrix = new Matrix4()
const turn = new Quaternion()
const still = new Quaternion()

export function createRaider(position: Vector3, target: Vector3): Raider {
  const forward = new Vector3().subVectors(target, position).normalize()
  return {
    position: position.clone(),
    velocity: forward.clone().multiplyScalar(CRUISE),
    rotation: new Quaternion(),
    forward,
    up: new Vector3(0, 1, 0),
    state: 'arrive',
    timer: 12,
    course: new Vector3(),
    shots: 0,
    reload: between(0.5, 2),
    clearView: false,
    lookAgain: 0,
  }
}

/** Fly past the target instead of into it. */
function breakOff(raider: Raider) {
  randomDirection(side).cross(raider.forward).normalize()
  raider.course.copy(raider.forward).multiplyScalar(0.7).add(side).normalize()
  raider.state = 'break'
  raider.timer = between(1.8, 3.2)
  raider.shots = 0
}

/** Head for the far side of a rock, or failing that, straight across the threat's path. */
function takeCover(raider: Raider, threat: Vector3, rocks: readonly Solid[]) {
  let best: Solid | null = null
  let bestDistance = COVER_RANGE
  for (const rock of rocks) {
    if (rock.scale < COVER_SIZE) continue
    const distance = rock.position.distanceTo(raider.position)
    if (distance > bestDistance || distance < rock.reach) continue
    // Never fly back towards the threat to reach it.
    point.subVectors(rock.position, raider.position)
    if (point.dot(side.subVectors(threat, raider.position)) > 0) continue
    best = rock
    bestDistance = distance
  }
  if (best) {
    point.subVectors(best.position, threat).setLength(best.reach + 25).add(best.position)
    raider.course.subVectors(point, raider.position).normalize()
  } else {
    side.subVectors(raider.position, threat).normalize()
    randomDirection(raider.course).cross(side).normalize().addScaledVector(raider.forward, 0.4).normalize()
  }
}

function decide(raider: Raider, situation: Situation, distance: number) {
  const { flight, rocks, raiders } = situation
  if (raider.state === 'flee') return
  const threat = situation.threat(raider)
  // Swerve again and again for as long as it is being chased.
  if (threat && (raider.state !== 'dodge' || raider.timer <= 0)) {
    takeCover(raider, threat, rocks)
    raider.state = 'dodge'
    raider.timer = between(0.6, 1.1)
    raider.shots = 0
    return
  }
  // Only two attack at a time. The rest circle until there is room.
  const attack = () => {
    const attackers = raiders.filter((other) => other !== raider && other.state === 'attack').length
    if (attackers < 2) {
      raider.state = 'attack'
      raider.timer = Infinity
      return
    }
    randomDirection(side)
    raider.course.subVectors(flight.position, raider.position).cross(side).normalize()
    raider.state = 'circle'
    raider.timer = between(1, 2)
  }
  if (raider.state === 'attack') {
    if (distance < BREAK_OFF_AT) breakOff(raider)
  } else if (raider.timer <= 0 || (raider.state === 'arrive' ? distance < 450 : distance > 650)) {
    attack()
  }
}

/** Bend `wanted` away from whatever is in the way. */
function avoid(raider: Raider, solids: readonly Solid[], room: number, speed: number) {
  for (const { position, reach } of solids) {
    point.subVectors(position, raider.position)
    const clearance = reach * room + 16
    const ahead = point.dot(raider.forward)
    if (ahead < 0 || ahead > speed * 1.4 + clearance) continue
    side.copy(raider.forward).multiplyScalar(ahead).sub(point)
    const miss = side.length()
    if (miss >= clearance || miss === 0) continue
    const urgency = 1 - Math.max(ahead - clearance, 0) / (speed * 1.4)
    wanted.addScaledVector(side, ((clearance - miss) / clearance / miss) * 3 * urgency)
  }
}

function shootAt(raider: Raider, dt: number, situation: Situation, distance: number) {
  raider.reload -= dt
  raider.lookAgain -= dt
  if (raider.lookAgain <= 0) {
    raider.lookAgain = 0.2
    raider.clearView =
      distance < GUN_RANGE * 1.2 &&
      !blocked(raider.position, situation.flight.position, situation.rocks) &&
      !blocked(raider.position, situation.flight.position, situation.station)
  }
  if (raider.reload > 0) return
  const lined = aim.lengthSq() > 0 && raider.forward.angleTo(aim) < GUN_CONE
  if (raider.shots === 0) {
    if (!lined || !raider.clearView || distance > GUN_RANGE) return
    raider.shots = BURST
  }
  muzzle.copy(MUZZLE).applyQuaternion(raider.rotation).add(raider.position)
  shot.copy(lined ? aim : raider.forward).normalize()
  shot.addScaledVector(randomDirection(side), GUN_SPREAD).normalize()
  shot.multiplyScalar(BOLT_SPEED).add(raider.velocity)
  situation.shoot(muzzle, shot)
  raider.shots--
  raider.reload = raider.shots > 0 ? BURST_INTERVAL : between(0.7, 1.5)
}

export function updateRaider(raider: Raider, dt: number, situation: Situation) {
  const { flight, rocks, station, raiders } = situation
  toTarget.subVectors(flight.position, raider.position)
  const distance = toTarget.length()
  raider.timer -= dt
  decide(raider, situation, distance)

  // Where to shoot, allowing for how far both ships move before the shot arrives.
  aim.subVectors(flight.velocity, raider.velocity).multiplyScalar(distance / BOLT_SPEED).add(toTarget)

  const targetSpeed = flight.velocity.length()
  let speed = CRUISE
  if (raider.state === 'arrive') {
    wanted.copy(toTarget)
    speed = targetSpeed + 120
  } else if (raider.state === 'attack') {
    wanted.copy(aim)
    speed = targetSpeed + (distance - 220) * 0.6
  } else {
    wanted.copy(raider.course)
    speed = raider.state === 'flee' ? CHASE : raider.state === 'dodge' ? 270 : Math.max(CRUISE, targetSpeed)
  }
  speed = MathUtils.clamp(speed, SLOWEST, CHASE)

  wanted.normalize()
  const current = raider.velocity.length()
  avoid(raider, rocks, 1, current)
  avoid(raider, station, 0.7, current)
  for (const other of raiders) {
    if (other === raider) continue
    const gap = point.subVectors(raider.position, other.position).length()
    if (gap > 0 && gap < 60) wanted.addScaledVector(point, (1 - gap / 60) / gap)
  }
  wanted.normalize()

  // Turn the nose, and bank into the turn.
  oldForward.copy(raider.forward)
  const rate = raider.state === 'dodge' ? DODGE_TURN_RATE : TURN_RATE
  const angle = raider.forward.angleTo(wanted)
  if (angle > 1e-4) {
    turn.setFromUnitVectors(raider.forward, wanted)
    still.identity().rotateTowards(turn, Math.min(rate, angle * 4) * dt)
    raider.forward.applyQuaternion(still).normalize()
  }
  lean.subVectors(raider.forward, oldForward).divideScalar(Math.max(dt, 1e-3)).multiplyScalar(1.5)
  lean.y += 0.5
  raider.up.lerp(lean, 1 - Math.exp(-3 * dt))
  side.crossVectors(raider.up, raider.forward)
  if (side.lengthSq() < 1e-4) side.set(1, 0, 0).cross(raider.forward)
  side.normalize()
  raider.up.crossVectors(raider.forward, side)
  raider.rotation.setFromRotationMatrix(matrix.makeBasis(side, raider.up, raider.forward))

  // Slide a little through turns.
  const reached = current + MathUtils.clamp(speed - current, -ACCELERATION * dt, ACCELERATION * dt)
  raider.velocity.lerp(point.copy(raider.forward).multiplyScalar(reached), 1 - Math.exp(-3 * dt))
  raider.velocity.setLength(Math.max(raider.velocity.length(), Math.min(reached, SLOWEST)))
  raider.position.addScaledVector(raider.velocity, dt)

  // Steering avoids nearly everything. This catches the rest.
  const keepOut = (centre: Vector3, radius: number) => {
    point.subVectors(raider.position, centre)
    const depth = radius - point.length()
    if (depth <= 0) return
    point.normalize()
    raider.position.addScaledVector(point, depth)
    const inward = raider.velocity.dot(point)
    if (inward < 0) raider.velocity.addScaledVector(point, -inward)
  }
  for (const rock of rocks) keepOut(rock.position, rock.scale + 7)
  keepOut(flight.position, 24)

  if (raider.state === 'attack' || raider.shots > 0) shootAt(raider, dt, situation, distance)
}
