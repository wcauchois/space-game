import * as THREE from 'three'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import type { Craft } from './craft.ts'
import { glow } from './sparks.ts'

const NEAR = 260 // metres within which ships are drawn in detail

function glowTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 64
  const context = canvas.getContext('2d')!
  const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32)
  gradient.addColorStop(0, '#fff')
  gradient.addColorStop(0.2, '#fff9')
  gradient.addColorStop(1, '#fff0')
  context.fillStyle = gradient
  context.fillRect(0, 0, 64, 64)
  return new THREE.CanvasTexture(canvas)
}
let map: THREE.Texture | undefined

/** A soft ball of light. */
export function createGlow(colour: number) {
  map ??= glowTexture()
  return new THREE.Sprite(new THREE.SpriteMaterial({ ...glow, map, color: colour }))
}

interface Look {
  /** In the model's space: x, y, z, then radius. */
  nozzles: number[][]
  flame: number
  glow: number
}

/** Draws ships exported by export_craft.py, with their engines lit. */
export function createCraftViews(count: number, { nozzles, flame: colour, glow: halo }: Look) {
  // Unit flame from z = 0 (nozzle) to z = -1 (tip).
  const cone = new THREE.CylinderGeometry(0, 1, 1, 12, 1, true).translate(0, 0.5, 0).rotateX(-Math.PI / 2)
  const flame = new THREE.MeshBasicMaterial({ ...glow, color: colour, opacity: 0.75, side: THREE.DoubleSide })
  const back = Math.min(...nozzles.map(([, , z]) => z))
  const object = new THREE.Group()
  const views = Array.from({ length: count }, () => {
    const ship = new THREE.Group()
    ship.visible = false
    const flames = nozzles.map(([x, y, z, radius]) => {
      const mesh = new THREE.Mesh(cone, flame)
      mesh.position.set(x, y, z)
      mesh.scale.set(radius, radius, radius)
      ship.add(mesh)
      return mesh
    })
    const light = createGlow(halo)
    light.position.z = back - 0.7
    ship.add(light)
    object.add(ship)
    return { ship, flames, light, near: null as THREE.Object3D | null, far: null as THREE.Object3D | null }
  })

  return {
    object,
    async load(url: string, environment: THREE.Texture) {
      const { scene } = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(url)
      scene.traverse((node) => {
        if (!(node instanceof THREE.Mesh)) return
        // As much fill light as the station gets, so they stand out from the clouds.
        node.material.envMap = environment
        node.material.envMapIntensity = 1.4
      })
      for (const view of views) {
        view.near = scene.getObjectByName('Near')!.clone()
        view.far = scene.getObjectByName('Far')!.clone()
        view.ship.add(view.near, view.far)
      }
    },
    /** `power` is how hard a ship's engines work, about 0 to 2. */
    show(crafts: readonly Craft[], power: (craft: Craft) => number, seconds: number, camera: THREE.Camera) {
      views.forEach(({ ship, flames, light, near, far }, i) => {
        const craft = crafts[i]
        ship.visible = craft !== undefined
        if (!craft) return
        ship.position.copy(craft.position)
        ship.quaternion.copy(craft.rotation)
        const distance = camera.position.distanceTo(craft.position)
        if (near && far) {
          near.visible = distance < NEAR
          far.visible = !near.visible
        }
        const output = power(craft) * (0.9 + 0.1 * Math.sin(seconds * 53 + i * 2))
        for (const mesh of flames) mesh.scale.z = mesh.scale.x * 9 * output
        // Big enough to pick out from far away.
        light.scale.setScalar((5 + distance * 0.018) * output)
      })
    },
  }
}
