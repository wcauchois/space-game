import { MathUtils, Matrix4, Quaternion, Vector3 } from 'three'
import type { Solid } from './collision.ts'

/** A ship flown by the computer. */
export interface Craft {
  position: Vector3
  velocity: Vector3
  rotation: Quaternion
  forward: Vector3
  up: Vector3
}

const point = new Vector3()
const side = new Vector3()
const lean = new Vector3()
const oldForward = new Vector3()
const matrix = new Matrix4()
const turn = new Quaternion()
const step = new Quaternion()

export function createCraft(position: Vector3, forward: Vector3, speed: number): Craft {
  return {
    position: position.clone(),
    velocity: forward.clone().multiplyScalar(speed),
    rotation: new Quaternion().setFromUnitVectors(new Vector3(0, 0, 1), forward),
    forward: forward.clone(),
    up: new Vector3(0, 1, 0),
  }
}

/** Bend a wanted direction away from whatever is in the way. `room` scales how wide a berth. */
export function avoid(craft: Craft, wanted: Vector3, solids: readonly Solid[], room = 1, except?: Solid) {
  const reaction = craft.velocity.length() * 1.4
  for (const solid of solids) {
    if (solid === except) continue
    point.subVectors(solid.position, craft.position)
    const clearance = solid.reach * room + 16
    const ahead = point.dot(craft.forward)
    if (ahead < 0 || ahead > reaction + clearance) continue
    side.copy(craft.forward).multiplyScalar(ahead).sub(point)
    const miss = side.length()
    if (miss >= clearance || miss === 0) continue
    const urgency = 1 - Math.max(ahead - clearance, 0) / Math.max(reaction, 1)
    wanted.addScaledVector(side, ((clearance - miss) / clearance / miss) * 3 * urgency)
  }
}

/** Turn towards a direction, banking into the turn, and fly at a speed. */
export function steer(
  craft: Craft,
  dt: number,
  wanted: Vector3,
  { speed, turnRate, acceleration, slowest = 0 }: { speed: number; turnRate: number; acceleration: number; slowest?: number },
) {
  const { position, velocity, rotation, forward, up } = craft
  oldForward.copy(forward)
  const angle = forward.angleTo(wanted)
  if (angle > 1e-4) {
    turn.setFromUnitVectors(forward, wanted)
    step.identity().rotateTowards(turn, Math.min(turnRate, angle * 4) * dt)
    forward.applyQuaternion(step).normalize()
  }
  lean.subVectors(forward, oldForward).divideScalar(Math.max(dt, 1e-3)).multiplyScalar(1.5)
  lean.y += 0.5
  up.lerp(lean, 1 - Math.exp(-3 * dt))
  side.crossVectors(up, forward)
  if (side.lengthSq() < 1e-4) side.set(1, 0, 0).cross(forward)
  side.normalize()
  up.crossVectors(forward, side)
  rotation.setFromRotationMatrix(matrix.makeBasis(side, up, forward))

  // Slide a little through turns: the course follows the nose late, the speed does not.
  const current = velocity.length()
  const reached = current + MathUtils.clamp(Math.max(speed, slowest) - current, -acceleration * dt, acceleration * dt)
  velocity.lerp(point.copy(forward).multiplyScalar(Math.max(reached, 0.01)), 1 - Math.exp(-3 * dt)).setLength(reached)
  position.addScaledVector(velocity, dt)
}

/** Push a craft out of a sphere. Steering avoids nearly everything; this catches the rest. */
export function keepOut({ position, velocity }: Craft, centre: Vector3, radius: number) {
  point.subVectors(position, centre)
  const depth = radius - point.length()
  if (depth <= 0) return
  point.normalize()
  position.addScaledVector(point, depth)
  const inward = velocity.dot(point)
  if (inward < 0) velocity.addScaledVector(point, -inward)
}
