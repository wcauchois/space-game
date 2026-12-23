import './style.css'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import nebulaUrl from '../assets/nebula.webp'
import shipUrl from '../assets/spaceship.glb?url'
import { createChaseCamera } from './chase-camera.ts'
import { createClouds } from './clouds.ts'
import { createDust } from './dust.ts'
import { createExhaust } from './exhaust.ts'
import { Flight, MAX_LIMIT, MIN_LIMIT } from './flight.ts'
import { createHud } from './hud.ts'
import { createInput } from './input.ts'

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

const ship = new THREE.Group()
ship.lookAt(-18, 4.5, -27.5) // start out facing the nebula and the rising star
scene.add(ship)
const exhaust = createExhaust()
ship.add(exhaust.object)
const dust = createDust()
scene.add(dust.object)
const clouds = createClouds(renderer)
scene.add(clouds.object)

const flight = new Flight()
flight.rotation.copy(ship.quaternion)
const { camera, zoom, update: updateCamera } = createChaseCamera(flight)
const hud = createHud(app)
const input = createInput(renderer.domElement, {
  toggleCoupled: () => {
    flight.coupled = !flight.coupled
  },
  changeLimit: (steps) => {
    flight.speedLimit = THREE.MathUtils.clamp(flight.speedLimit + steps * 10, MIN_LIMIT, MAX_LIMIT)
  },
  zoom,
})

function resize() {
  const { clientWidth: width, clientHeight: height } = app
  renderer.setSize(width, height)
  camera.aspect = width / height
  clouds.resize(width, height)
}
window.addEventListener('resize', resize)
resize()

let last = performance.now()
renderer.setAnimationLoop((now) => {
  const dt = THREE.MathUtils.clamp((now - last) / 1000, 0, 0.05)
  last = now

  flight.update(dt, input.read())
  ship.position.copy(flight.position)
  ship.quaternion.copy(flight.rotation)
  exhaust.update(now / 1000, flight.power)

  if (!input.isFreeLook()) {
    // Swing back behind the ship the short way round.
    input.look.yaw = Math.atan2(Math.sin(input.look.yaw), Math.cos(input.look.yaw))
    input.look.yaw = THREE.MathUtils.damp(input.look.yaw, 0, 6, dt)
    input.look.pitch = THREE.MathUtils.damp(input.look.pitch, 0, 6, dt)
  }
  updateCamera(dt, input.look)
  dust.update(camera, flight.velocity)
  hud.update(flight, camera, input.stick, input.isFlying())
  clouds.render(camera, ship, flight.power)
  renderer.render(scene, camera)
})

try {
  const { scene: model } = await new GLTFLoader().loadAsync(shipUrl)
  model.traverse((node) => {
    // Match the glowing discs inside the nozzles to the exhaust colour.
    if (node instanceof THREE.Mesh && node.material.name === 'exhaust') {
      node.material.emissive.set(0x9fdcff)
    }
  })
  ship.add(model)
} catch (error) {
  console.error(error)
  app.append('Could not load the spaceship. If you use Git LFS, run "git lfs pull".')
}
