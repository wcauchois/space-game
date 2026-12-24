import { type Camera, DoubleSide, Plane, Quaternion, Ray, Vector3 } from 'three'
import type { HitPointInfo, MeshBVH } from 'three-mesh-bvh'
import type { Flight } from './flight.ts'

/** Something the ship can hit: a mesh, placed by position, rotation and uniform scale. */
export interface Solid {
  bvh: MeshBVH
  position: Vector3
  rotation: Quaternion
  scale: number
  /** No part of it is further than this from its position, in metres. */
  reach: number
  /** Present if a hit can knock it away. */
  loose?: { velocity: Vector3; mass: number }
}

/** The ship's solid shape, as spheres in ship space: x, y, z, radius. */
const HULL = [
  [6, 1.8, -6, 4.4], // engines
  [-6, 1.8, -6, 4.4],
  ...[-1, 3.5, 7.5].flatMap((z) => [
    [5.7, 2.4, z, 2.9], // barrels
    [-5.7, 2.4, z, 2.9],
  ]),
  [0, -2.5, -6, 3.5], // cockpit
  [0, -3.5, 0, 2.9],
].map(([x, y, z, radius]) => ({ centre: new Vector3(x, y, z), radius }))
const SHIP_REACH = 14 // no part of the ship is further than this from its centre
const SHIP_MASS = 250 // in the units of `loose.mass`: a rock this heavy is about 6 m in radius
const MAX_STEP = 2 // metres; smaller than the spheres, so nothing passes through a wall
const BOUNCE = 0.3
const UNCUT = 1e9 // plane distance that hides nothing

/** Give this to materials that may come between the camera and the ship. */
export const cutaway = new Plane(new Vector3(0, 0, 1), UNCUT)

const local = new Vector3()
const centre = new Vector3()
const push = new Vector3()
const step = new Vector3()
const relative = new Vector3()
const inverse = new Quaternion()
const ray = new Ray()
const hit: HitPointInfo = { point: new Vector3(), distance: 0, faceIndex: 0 }

const toLocal = (solid: Solid, point: Vector3) =>
  local
    .subVectors(point, solid.position)
    .applyQuaternion(inverse.copy(solid.rotation).invert())
    .divideScalar(solid.scale)

/** Distance in metres along a ray to a solid's surface, or null if it misses. */
export function raycast(solid: Solid, origin: Vector3, direction: Vector3, far: number) {
  ray.origin.copy(toLocal(solid, origin))
  ray.direction.copy(direction).applyQuaternion(inverse)
  const found = solid.bvh.raycastFirst(ray, DoubleSide, 0, far / solid.scale)
  return found ? found.distance * solid.scale : null
}

/** The part of a solid's surface closest to a point. */
export function nearestPoint(solid: Solid, point: Vector3, result: Vector3) {
  solid.bvh.closestPointToPoint(toLocal(solid, point), hit)
  return result
    .copy(hit.point)
    .multiplyScalar(solid.scale)
    .applyQuaternion(solid.rotation)
    .add(solid.position)
}

const along = new Vector3()

/** Distance in metres from one point towards another to the first solid in between, or null. */
export function firstHit(from: Vector3, to: Vector3, solids: readonly Solid[]) {
  const length = along.subVectors(to, from).length()
  if (length === 0) return null
  along.divideScalar(length)
  let first: number | null = null
  for (const solid of solids) {
    // Most are nowhere near the line, so rule those out cheaply.
    centre.subVectors(solid.position, from)
    const ahead = Math.min(Math.max(centre.dot(along), 0), length)
    if (centre.addScaledVector(along, -ahead).lengthSq() > solid.reach ** 2) continue
    const distance = raycast(solid, from, along, first ?? length)
    if (distance !== null) first = distance
  }
  return first
}

export const blocked = (from: Vector3, to: Vector3, solids: readonly Solid[]) =>
  firstHit(from, to, solids) !== null

/** Whether something small moving between two points hits the ship. */
export function hitsShip(flight: Flight, from: Vector3, to: Vector3) {
  inverse.copy(flight.rotation).invert()
  relative.subVectors(from, flight.position).applyQuaternion(inverse)
  along.subVectors(to, from).applyQuaternion(inverse)
  const lengthSq = along.lengthSq()
  return HULL.some((sphere) => {
    centre.subVectors(sphere.centre, relative)
    const at = lengthSq > 0 ? Math.min(Math.max(centre.dot(along) / lengthSq, 0), 1) : 0
    return centre.addScaledVector(along, -at).length() < sphere.radius + 0.5
  })
}

let hardest = 0 // fastest contact so far in this call to `collide`

/** Push the ship out of one solid. Returns whether they touched. */
function separate(flight: Flight, solid: Solid) {
  const { bvh, scale, loose } = solid
  if (flight.position.distanceTo(solid.position) > solid.reach + SHIP_REACH) return false
  if (!bvh.closestPointToPoint(toLocal(solid, flight.position), hit, 0, SHIP_REACH / scale)) return false
  let touched = false
  // The lighter of the two moves more. Things that are fixed take none of it.
  const give = loose ? loose.mass / (loose.mass + SHIP_MASS) : 1
  for (const sphere of HULL) {
    centre.copy(sphere.centre).applyQuaternion(flight.rotation).add(flight.position)
    if (!bvh.closestPointToPoint(toLocal(solid, centre), hit, 0, sphere.radius / scale)) continue
    push.subVectors(local, hit.point).multiplyScalar(scale)
    const distance = push.length()
    if (distance === 0 || distance >= sphere.radius) continue
    touched = true
    push.divideScalar(distance).applyQuaternion(solid.rotation)
    const overlap = sphere.radius - distance
    flight.position.addScaledVector(push, overlap * give)
    relative.copy(flight.velocity)
    if (loose) {
      solid.position.addScaledVector(push, -overlap * (1 - give))
      relative.sub(loose.velocity)
    }
    const closing = relative.dot(push)
    if (closing >= 0) continue
    hardest = Math.max(hardest, -closing)
    // Slow contact just rests against the surface instead of jittering.
    const change = -closing * (closing < -5 ? 1 + BOUNCE : 1)
    flight.velocity.addScaledVector(push, change * give)
    loose?.velocity.addScaledVector(push, -change * (1 - give))
  }
  return touched
}

/**
 * Keep the ship out of every solid. `from` is where it was before this frame's move.
 * Returns the speed of the hardest hit in metres per second, 0 for none.
 */
export function collide(dt: number, flight: Flight, from: Vector3, solids: readonly Solid[]) {
  const travel = flight.position.distanceTo(from)
  const near = solids.filter(
    ({ position, reach }) => from.distanceTo(position) < reach + SHIP_REACH + travel,
  )
  if (near.length === 0) return 0
  hardest = 0
  const steps = Math.max(1, Math.ceil(travel / MAX_STEP))
  step.subVectors(flight.position, from).divideScalar(steps)
  flight.position.copy(from)
  for (let i = 0; i < steps; i++) {
    flight.position.add(step)
    for (const solid of near) {
      // Once deflected, spend the rest of the frame on the new course.
      if (separate(flight, solid)) step.copy(flight.velocity).multiplyScalar(dt / steps)
    }
  }
  return hardest
}

/** If something blocks the camera's view of the ship, cut away the part in the way. */
export function reveal(camera: Camera, ship: Vector3, solids: readonly Solid[]) {
  cutaway.constant = UNCUT
  const length = camera.position.distanceTo(ship)
  for (const solid of solids) {
    if (ship.distanceTo(solid.position) > solid.reach + length) continue
    ray.origin.copy(toLocal(solid, ship))
    ray.direction.copy(toLocal(solid, camera.position)).sub(ray.origin).normalize()
    if (!solid.bvh.raycastFirst(ray, DoubleSide, 0, length / solid.scale)) continue
    camera.getWorldDirection(cutaway.normal)
    cutaway.constant = SHIP_REACH - cutaway.normal.dot(ship)
    return
  }
}
