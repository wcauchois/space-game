import {
  AdditiveBlending,
  Color,
  Group,
  MathUtils,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Quaternion,
  TorusGeometry,
  Vector3,
} from 'three'
import type { Flight } from './flight.ts'

// The pale ring on the starboard drum's hub, in station space. Follows build_station.py:
// change these by hand if the drum moves.
const PORT = new Vector3(200.3, 214.6, 150.2)
const OUTWARD = new Vector3(0.8, 0.02, 0.6).normalize()

const DOCKED_AT = 11.2 // metres from the port to the ship's centre: nose just off the ring
const BARREL_HEIGHT = 2.4 // the barrels, not the ship's centre, line up with the port
const RANGE = 300
const PROMPT_RANGE = 700
const MAX_START_SPEED = 100
const DOCK_SPEED = 40
const DOCK_ACCELERATION = 30
const EASE = 6 // braking towards the target, metres per second squared
const TURN_RATE = 0.7
const BACK_OUT = 50 // metres
const BACK_OUT_SPEED = 15

const RINGS = [40, 90, 140, 190, 240]
const IDLE = new Color(0x4fc8ff)
const ACTIVE = new Color(0x5dff9b)

type State = 'free' | 'docking' | 'docked' | 'undocking'

/** The docking port: guide rings, and the autopilot that takes the ship in and out. */
export function createDocking(station: { matrixWorld: Matrix4 }) {
  const port = PORT.clone().applyMatrix4(station.matrixWorld)
  const outward = OUTWARD.clone().transformDirection(station.matrixWorld)
  // Nose into the port, station's up.
  const right = new Vector3(0, 1, 0).cross(outward).normalize().negate()
  const inward = outward.clone().negate()
  const up = inward.clone().cross(right)
  const attitude = new Quaternion().setFromRotationMatrix(new Matrix4().makeBasis(right, up, inward))
  /** Where the ship's centre travels: this point plus some distance along `outward`. */
  const axis = port.clone().addScaledVector(up, -BARREL_HEIGHT)

  let state: State = 'free'
  const offset = new Vector3()
  const target = new Vector3()
  const velocity = new Vector3()
  const rotation = new Quaternion()

  const object = new Group()
  object.position.copy(port)
  object.quaternion.copy(attitude)
  const geometry = new TorusGeometry(26, 0.35, 8, 64)
  const rings = RINGS.map((distance) => {
    const material = new MeshBasicMaterial({
      transparent: true,
      blending: AdditiveBlending,
      depthWrite: false,
      toneMapped: false,
    })
    const ring = new Mesh(geometry, material)
    ring.position.z = -distance
    object.add(ring)
    return ring
  })

  /** Splits the ship's position into distance out from the port and distance off its axis. */
  function locate(flight: Flight) {
    offset.subVectors(flight.position, axis)
    const out = offset.dot(outward)
    const side = offset.addScaledVector(outward, -out).length()
    return { out, side }
  }

  function readiness(flight: Flight) {
    const { out, side } = locate(flight)
    const distance = Math.hypot(out, side)
    if (distance > PROMPT_RANGE) return 'far'
    // The way in must be clear, so the ship has to be in front of the drum.
    if (distance > RANGE || out < DOCKED_AT || side > out * 1.7) return 'astray'
    return flight.velocity.length() > MAX_START_SPEED ? 'fast' : 'ready'
  }

  function steer(dt: number, flight: Flight, topSpeed: number) {
    target.sub(flight.position)
    const distance = target.length()
    const speed = Math.min(topSpeed, Math.sqrt(2 * EASE * distance), distance / dt)
    target.setLength(distance > 0 ? speed : 0).sub(flight.velocity)
    velocity.copy(flight.velocity).add(target.clampLength(0, DOCK_ACCELERATION * dt))
    const angle = flight.rotation.angleTo(attitude)
    const turn = Math.min(TURN_RATE, angle * 1.5 + 0.05) * dt
    flight.autopilot(dt, velocity, rotation.copy(flight.rotation).rotateTowards(attitude, turn))
    return distance
  }

  return {
    object,
    port,
    /** The autopilot is flying, or the ship is held in the port. */
    get engaged() {
      return state !== 'free'
    },
    get docked() {
      return state === 'docked'
    },
    /** Dock, cancel or undock, whichever makes sense now. */
    toggle(flight: Flight) {
      if (state === 'docking') state = 'free'
      else if (state === 'docked') state = 'undocking'
      else if (state === 'free' && readiness(flight) === 'ready') state = 'docking'
    },
    /** Put the ship straight into the port. */
    hold(flight: Flight) {
      flight.position.copy(axis).addScaledVector(outward, DOCKED_AT)
      flight.velocity.set(0, 0, 0)
      flight.rotation.copy(attitude)
      state = 'docked'
    },
    /** Fly the ship for one frame. Call instead of flight.update while engaged. */
    update(dt: number, flight: Flight) {
      if (dt <= 0) return
      if (state === 'docked') {
        flight.autopilot(dt, velocity.set(0, 0, 0), attitude)
        return
      }
      if (state === 'undocking') {
        target.copy(axis).addScaledVector(outward, DOCKED_AT + BACK_OUT)
        if (steer(dt, flight, BACK_OUT_SPEED) < 1) state = 'free'
        return
      }
      // Stay back until the ship is on the axis and straight, then slide in.
      const { side } = locate(flight)
      const angle = flight.rotation.angleTo(attitude)
      const back = MathUtils.clamp(side * 1.5 + angle * 60 - 1, 0, 120)
      target.copy(axis).addScaledVector(outward, DOCKED_AT + back)
      if (steer(dt, flight, DOCK_SPEED) < 0.05 && back === 0) {
        flight.position.copy(target.copy(axis).addScaledVector(outward, DOCKED_AT))
        state = 'docked'
      }
    },
    /** Lights that run along the rings towards the port. */
    animate(seconds: number, flight: Flight) {
      object.visible = state !== 'docked' && flight.position.distanceTo(port) < 2500
      rings.forEach(({ material }, i) => {
        const wave = (seconds * 0.8 + i / rings.length) % 1
        material.color.copy(state === 'free' ? IDLE : ACTIVE)
        material.opacity = 0.25 + 0.75 * (1 - wave) ** 3
      })
    },
    prompt(flight: Flight) {
      if (state === 'docking') return 'Docking. Press F to cancel'
      if (state === 'docked') return 'Docked. Press F to undock'
      if (state === 'undocking') return 'Undocking'
      switch (readiness(flight)) {
        case 'far':
          return ''
        case 'astray':
          return 'Follow the rings to dock'
        case 'fast':
          return `Slow to ${MAX_START_SPEED} m/s to dock`
        case 'ready':
          return 'Press F to dock'
      }
    },
  }
}
