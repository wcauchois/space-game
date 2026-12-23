import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { type HitPointInfo, MeshBVH } from 'three-mesh-bvh'
import stationUrl from '../assets/spacestation.glb?url'
import type { Flight } from './flight.ts'

/** Right of the opening view, against the clouds. */
export const STATION_POSITION = new THREE.Vector3(-377, 150, -1307)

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
].map(([x, y, z, radius]) => ({ centre: new THREE.Vector3(x, y, z), radius }))
const REACH = 14 // no part of the ship is further than this from its centre
const MAX_STEP = 2 // metres; smaller than the spheres, so nothing passes through a wall
const BOUNCE = 0.3
const UNCUT = 1e9 // plane distance that hides nothing

/** Every triangle in one plain geometry, in station space. */
function solidGeometry(root: THREE.Object3D) {
  const positions: number[] = []
  const indices: number[] = []
  const point = new THREE.Vector3()
  root.updateMatrixWorld(true)
  root.traverse((node) => {
    if (!(node instanceof THREE.Mesh)) return
    const { position } = node.geometry.attributes
    const { index } = node.geometry as THREE.BufferGeometry
    const first = positions.length / 3
    for (let i = 0; i < position.count; i++) {
      point.fromBufferAttribute(position, i).applyMatrix4(node.matrixWorld)
      positions.push(point.x, point.y, point.z)
    }
    for (let i = 0; i < index!.count; i++) indices.push(first + index!.getX(i))
  })
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setIndex(indices)
  return geometry
}

export function createStation() {
  const object = new THREE.Group()
  object.position.copy(STATION_POSITION)
  // Show its front to the opening view.
  object.rotation.y = Math.atan2(-STATION_POSITION.x, -STATION_POSITION.z)
  object.updateMatrixWorld()
  const toStation = object.matrixWorld.clone().invert()

  let solid: MeshBVH | undefined
  const target = new THREE.Vector3()
  const local = new THREE.Vector3()
  const centre = new THREE.Vector3()
  const push = new THREE.Vector3()
  const ray = new THREE.Ray()
  // Hides the hull on the near side of this plane.
  const cutaway = new THREE.Plane(new THREE.Vector3(0, 0, 1), UNCUT)
  const hit: HitPointInfo = { point: new THREE.Vector3(), distance: 0, faceIndex: 0 }

  function separate(flight: Flight) {
    local.copy(flight.position).applyMatrix4(toStation)
    if (!solid!.closestPointToPoint(local, hit, 0, REACH)) return
    for (const sphere of HULL) {
      centre.copy(sphere.centre).applyQuaternion(flight.rotation).add(flight.position)
      local.copy(centre).applyMatrix4(toStation)
      if (!solid!.closestPointToPoint(local, hit, 0, sphere.radius)) continue
      push.subVectors(local, hit.point)
      const distance = push.length()
      if (distance === 0 || distance >= sphere.radius) continue
      push.divideScalar(distance).transformDirection(object.matrixWorld)
      flight.position.addScaledVector(push, sphere.radius - distance)
      const closing = flight.velocity.dot(push)
      // Slow contact just rests against the hull instead of jittering.
      if (closing < 0) flight.velocity.addScaledVector(push, -closing * (closing < -5 ? 1 + BOUNCE : 1))
    }
  }

  return {
    object,
    async load(environment: THREE.Texture) {
      const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
      const { scene: model } = await loader.loadAsync(stationUrl)
      solid = new MeshBVH(solidGeometry(model))
      model.traverse((node) => {
        if (!(node instanceof THREE.Mesh)) return
        // More fill light than the ship gets: out here the glowing clouds are all around it.
        node.material.envMap = environment
        node.material.clippingPlanes = [cutaway]
        node.material.envMapIntensity = 1.4
        // Any brighter and tone mapping washes the orange windows out to pink.
        node.material.emissiveIntensity = Math.min(node.material.emissiveIntensity, 0.8)
        if (node.material.name === 'Orange lights') node.material.color.multiplyScalar(0.1)
      })
      object.add(model)
    },
    /** If the hull blocks the camera's view of the ship, cut away the part in the way. */
    reveal(camera: THREE.Camera, ship: THREE.Vector3) {
      cutaway.constant = UNCUT
      if (!solid || ship.distanceTo(STATION_POSITION) > 700) return
      ray.origin.copy(ship).applyMatrix4(toStation)
      local.copy(camera.position).applyMatrix4(toStation)
      ray.direction.subVectors(local, ray.origin).normalize()
      if (!solid.raycastFirst(ray, THREE.DoubleSide, 0, local.distanceTo(ray.origin))) return
      camera.getWorldDirection(cutaway.normal)
      cutaway.constant = REACH - cutaway.normal.dot(ship)
    },
    /** Keep the ship out of the hull. `from` is where it was before this frame's move. */
    collide(flight: Flight, from: THREE.Vector3) {
      if (!solid) return
      const travel = flight.position.distanceTo(from)
      if (flight.position.distanceTo(STATION_POSITION) > 520 + travel) return
      const steps = Math.max(1, Math.ceil(travel / MAX_STEP))
      target.copy(flight.position).sub(from).divideScalar(steps)
      flight.position.copy(from)
      for (let i = 0; i < steps; i++) {
        flight.position.add(target)
        separate(flight)
        // Once deflected, spend the rest of the frame moving along the wall.
        const into = target.dot(push)
        if (into < 0 && push.lengthSq() > 0) target.addScaledVector(push, -into)
        push.set(0, 0, 0)
      }
    },
  }
}
