import { MathUtils, Quaternion, Vector3 } from 'three'

/** Pilot input. Every axis is -1..1. */
export interface Controls {
  forward: number
  right: number
  up: number
  pitch: number // + is nose up
  yaw: number // + is nose right
  roll: number // + is clockwise
  boost: boolean
  brake: boolean
}

export const MIN_LIMIT = 20
const MAX_LIMIT = 200
export const BOOST_SPEED = 450

// Metres per second squared. The main engines are much stronger than the rest.
const MAIN = 55
const RETRO = 38
const STRAFE = 30
const BOOST_FACTOR = 2.5
const BRAKE_FACTOR = 2.5
const STRAFE_SPEED_FACTOR = 0.5

// Radians per second (squared): pitch, yaw, roll.
const TURN_RATE = new Vector3(0.85, 0.65, 1.6)
const TURN_ACCELERATION = new Vector3(2.0, 1.5, 4.0)

const approach = (from: number, to: number, step: number) =>
  from + MathUtils.clamp(to - from, -step, step)

/**
 * Six-axis flight. Ship space matches spaceship.glb: nose +Z, up +Y, right -X.
 *
 * Coupled: thrusters chase the velocity the stick asks for, so the ship stops when you
 * let go and drifts through turns until they catch up. Decoupled: input is raw thrust
 * and momentum is kept, so the ship can face one way while travelling another.
 */
export class Flight {
  readonly position = new Vector3()
  readonly rotation = new Quaternion()
  readonly velocity = new Vector3()
  /** Ship-space acceleration over the last step. */
  readonly acceleration = new Vector3()
  coupled = true
  speedLimit = 120
  /** Multiplies thrust and top speeds. */
  engine = 1
  /** Main engine output: 0 idle, 1 full, up to 1.6 when boosting. */
  power = 0

  get maxLimit() {
    return Math.round((MAX_LIMIT * this.engine) / 10) * 10
  }

  private readonly spin = new Vector3()
  private readonly local = new Vector3()
  private readonly wanted = new Vector3()
  private readonly inverse = new Quaternion()
  private readonly turn = new Quaternion()

  update(dt: number, input: Controls) {
    if (dt <= 0) return
    this.updateRotation(dt, input)
    this.updateVelocity(dt, input)
    this.position.addScaledVector(this.velocity, dt)
  }

  /** Move as told instead of by pilot input, keeping the instruments and engines in step. */
  autopilot(dt: number, velocity: Vector3, rotation: Quaternion) {
    this.inverse.copy(this.rotation).invert()
    this.acceleration
      .subVectors(velocity, this.velocity)
      .divideScalar(dt)
      .applyQuaternion(this.inverse)
    this.velocity.copy(velocity)
    this.rotation.copy(rotation)
    this.spin.set(0, 0, 0)
    this.power = MathUtils.damp(this.power, MathUtils.clamp(this.acceleration.z / MAIN, 0, 1), 3, dt)
    this.position.addScaledVector(velocity, dt)
  }

  private updateRotation(dt: number, input: Controls) {
    const { spin } = this
    spin.x = approach(spin.x, -input.pitch * TURN_RATE.x, TURN_ACCELERATION.x * dt)
    spin.y = approach(spin.y, -input.yaw * TURN_RATE.y, TURN_ACCELERATION.y * dt)
    spin.z = approach(spin.z, input.roll * TURN_RATE.z, TURN_ACCELERATION.z * dt)
    const angle = spin.length() * dt
    if (angle > 0) {
      this.turn.setFromAxisAngle(this.wanted.copy(spin).normalize(), angle)
      this.rotation.multiply(this.turn).normalize()
    }
  }

  private updateVelocity(dt: number, input: Controls) {
    const { local, wanted, acceleration } = this
    this.inverse.copy(this.rotation).invert()
    local.copy(this.velocity).applyQuaternion(this.inverse)
    acceleration.copy(local)

    const boost = this.engine * (input.brake ? BRAKE_FACTOR : input.boost ? BOOST_FACTOR : 1)
    const boostSpeed = BOOST_SPEED * this.engine
    const main = MAIN * boost
    const retro = RETRO * boost
    const strafe = STRAFE * boost

    if (this.coupled || input.brake) {
      const top = input.boost ? boostSpeed : this.speedLimit
      wanted.set(-input.right * STRAFE_SPEED_FACTOR, input.up * STRAFE_SPEED_FACTOR, input.forward)
      wanted.multiplyScalar(input.brake ? 0 : top)
      local.x = approach(local.x, wanted.x, strafe * dt)
      local.y = approach(local.y, wanted.y, strafe * dt)
      local.z = approach(local.z, wanted.z, (wanted.z > local.z ? main : retro) * dt)
    } else {
      const before = local.length()
      local.x -= input.right * strafe * dt
      local.y += input.up * strafe * dt
      local.z += input.forward * (input.forward > 0 ? main : retro) * dt
      // The limiter stops thrust from adding speed, but never takes momentum away.
      const top = Math.max(before, input.boost ? boostSpeed : this.speedLimit)
      local.clampLength(0, top)
    }

    acceleration.subVectors(local, acceleration).divideScalar(dt)
    this.velocity.copy(local).applyQuaternion(this.rotation)

    // Keep the engines lit while the pilot holds the throttle, even at top speed.
    const held = input.brake ? 0 : Math.max(input.forward, 0) * (input.boost ? 1.3 : 0.55)
    const target = MathUtils.clamp(Math.max(held, acceleration.z / (MAIN * this.engine)), 0, 1.6)
    this.power = MathUtils.damp(this.power, target, target > this.power ? 7 : 3, dt)
  }
}
