import './style.css'
import * as THREE from 'three'
import { ArcballControls } from 'three/addons/controls/ArcballControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import nebulaUrl from '../assets/nebula.webp'
import shipUrl from '../assets/spaceship.glb?url'
import { createExhaust } from './exhaust.ts'

const app = document.querySelector<HTMLDivElement>('#app')!

const renderer = new THREE.WebGLRenderer({ antialias: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
renderer.toneMapping = THREE.NeutralToneMapping
app.append(renderer.domElement)

const scene = new THREE.Scene()
scene.background = new THREE.Color(0x0a0a14)
new THREE.TextureLoader().load(nebulaUrl, (nebula) => {
  nebula.mapping = THREE.EquirectangularReflectionMapping
  nebula.colorSpace = THREE.SRGBColorSpace
  scene.background = nebula
})
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment()).texture
scene.environmentIntensity = 0.5

const sun = new THREE.DirectionalLight(0xfff2dd, 2.5)
sun.position.set(20, 15, 25)
scene.add(sun)

// The ship is ~21 m long, centred on the origin, nose towards +Z.
// This is the direction the original render was framed from.
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 500)
camera.position.set(18, -4.5, 27.5)

const controls = new ArcballControls(camera, renderer.domElement, scene)
controls.setGizmosVisible(false)
controls.enablePan = false
controls.minDistance = 8
controls.maxDistance = 120

function resize() {
  const { clientWidth: width, clientHeight: height } = app
  renderer.setSize(width, height)
  camera.aspect = width / height
  camera.updateProjectionMatrix()
}
window.addEventListener('resize', resize)
resize()

const exhaust = createExhaust()

renderer.setAnimationLoop((milliseconds) => {
  exhaust.update(milliseconds / 1000)
  renderer.render(scene, camera)
})

try {
  const { scene: ship } = await new GLTFLoader().loadAsync(shipUrl)
  ship.traverse((node) => {
    // Match the glowing discs inside the nozzles to the exhaust colour.
    if (node instanceof THREE.Mesh && node.material.name === 'exhaust') {
      node.material.emissive.set(0x9fdcff)
    }
  })
  ship.add(exhaust.object)
  scene.add(ship)
} catch (error) {
  console.error(error)
  app.append('Could not load the spaceship. If you use Git LFS, run "git lfs pull".')
}
