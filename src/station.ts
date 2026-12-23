import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { MeshBVH } from 'three-mesh-bvh'
import stationUrl from '../assets/spacestation.glb?url'
import { cutaway, type Solid } from './collision.ts'

/** Right of the opening view, against the clouds. */
export const STATION_POSITION = new THREE.Vector3(-377, 150, -1307)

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
  const solids: Solid[] = []

  return {
    object,
    /** Empty until the model has loaded. */
    solids: solids as readonly Solid[],
    async load(environment: THREE.Texture) {
      const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
      const { scene: model } = await loader.loadAsync(stationUrl)
      const geometry = solidGeometry(model)
      geometry.computeBoundingSphere()
      const { center, radius } = geometry.boundingSphere!
      solids.push({
        bvh: new MeshBVH(geometry),
        position: object.position,
        rotation: object.quaternion,
        scale: 1,
        reach: center.length() + radius,
      })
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
  }
}
