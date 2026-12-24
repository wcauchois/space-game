import './style.css'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import nebulaUrl from '../assets/nebula.webp'
import shipUrl from '../assets/spaceship.glb?url'
import { BELT_END, createAsteroids } from './asteroids.ts'
import { createCargo, UPGRADE_KINDS } from './cargo.ts'
import { createChaseCamera } from './chase-camera.ts'
import { createClouds } from './clouds.ts'
import { collide, reveal } from './collision.ts'
import { createCombat } from './combat.ts'
import { createCombatView } from './combat-view.ts'
import { createDefence } from './defence.ts'
import { createDocking } from './docking.ts'
import { createDust } from './dust.ts'
import { createExhaust } from './exhaust.ts'
import { Flight, MIN_LIMIT } from './flight.ts'
import { createHud } from './hud.ts'
import { createInput } from './input.ts'
import { createMiners } from './miners.ts'
import { createMining } from './mining.ts'
import { createSound } from './sound.ts'
import { createStation, STATION_POSITION } from './station.ts'

const app = document.querySelector<HTMLDivElement>('#app')!

const renderer = new THREE.WebGLRenderer({ antialias: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
renderer.toneMapping = THREE.NeutralToneMapping
renderer.localClippingEnabled = true // for cutaway in collision.ts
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
const station = createStation()
scene.add(station.object)
const docking = createDocking(station.object)
scene.add(docking.object)
const clearing = new THREE.Line3(STATION_POSITION, BELT_END)
const clouds = createClouds(renderer, clearing)
scene.add(clouds.object)
const asteroids = createAsteroids(clouds.noise, scene.environment)
scene.add(asteroids.object)
const cargo = createCargo()
const sound = createSound()
const mining = createMining(asteroids, cargo, {
  cracked: ({ scale, position }) =>
    sound.play((sounds) => sounds.crack(scale, position.distanceTo(flight.position))),
  collected: (ore) => sound.play((sounds) => sounds.collect(ore)),
})
scene.add(mining.object)
const miners = createMiners(asteroids, mining, ({ scale, position }) =>
  sound.play((sounds) => sounds.crack(scale, position.distanceTo(flight.position))),
)
scene.add(miners.object)
const defence = createDefence()
const combat = createCombat(cargo, defence, clearing, docking.port, {
  raid: () => sound.play((sounds) => sounds.alarm()),
  shot: (distance) => sound.play((sounds) => sounds.shot(distance)),
  hurt: (stoppedBy) => {
    combatView.impact(flight, stoppedBy)
    sound.play((sounds) => sounds.hurt(stoppedBy))
  },
  launched: () => sound.play((sounds) => sounds.launched()),
  exploded: (position, velocity, size) => {
    combatView.explode(position, velocity, size)
    const distance = position.distanceTo(flight.position)
    sound.play((sounds) => sounds.exploded(distance, size === 'ship'))
  },
  // Raiders carry what they took from others.
  killed: ({ position, velocity }) => {
    const drift = velocity.clone().multiplyScalar(0.3)
    mining.release('copper', 3, position, drift, 8)
    if (Math.random() < 0.5) mining.release('gold', 1, position, drift, 8)
  },
})
const combatView = createCombatView(combat)
scene.add(combatView.object)

const flight = new Flight()
flight.engine = cargo.strength('engine')
flight.rotation.copy(ship.quaternion)
const { camera, zoom, update: updateCamera } = createChaseCamera(flight)
const hud = createHud(app)
const input = createInput(renderer.domElement, {
  toggleCoupled: () => {
    flight.coupled = !flight.coupled
  },
  dock: () => {
    if (!defence.destroyed) docking.toggle(flight)
  },
  sell: () => {
    if (!docking.docked) return
    const earned = cargo.sellAll()
    sound.play((sounds) => (earned > 0 ? sounds.sold() : sounds.refused()))
  },
  buy: (number) => {
    const kind = UPGRADE_KINDS[number - 1]
    if (!docking.docked || !kind) return
    const bought = cargo.buy(kind)
    flight.engine = cargo.strength('engine')
    sound.play((sounds) => (bought ? sounds.bought() : sounds.refused()))
  },
  repair: () => {
    if (!docking.docked) return
    const repaired = defence.repair(cargo)
    sound.play((sounds) => (repaired ? sounds.bought() : sounds.refused()))
  },
  toggleMute: () => sound.toggleMute(),
  fire: () => {
    if (docking.engaged || defence.destroyed) return
    if (!combat.fire(flight)) sound.play((sounds) => sounds.refused())
  },
  changeLimit: (steps) => {
    flight.speedLimit = THREE.MathUtils.clamp(flight.speedLimit + steps * 10, MIN_LIMIT, flight.maxLimit)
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

const solids = () => [...station.solids, ...asteroids.rocks]
const before = new THREE.Vector3()
let last = performance.now()
let wasDocked = false
let lastImpact = 0
let wreckedFor = 0 // seconds since the ship was destroyed

function loseShip() {
  combatView.explode(flight.position, flight.velocity, 'ship')
  sound.play((sounds) => sounds.exploded(0, true))
  combat.shipLost()
  cargo.lose()
  flight.velocity.set(0, 0, 0)
  flight.power = 0
  ship.visible = false
}

function replaceShip() {
  wreckedFor = 0
  defence.restore()
  docking.hold(flight)
  ship.visible = true
}

renderer.setAnimationLoop((now) => {
  const dt = THREE.MathUtils.clamp((now - last) / 1000, 0, 0.05)
  last = now

  before.copy(flight.position)
  if (defence.destroyed) {
    wreckedFor += dt
    input.stick.x = input.stick.y = 0
    if (wreckedFor > 3.5) replaceShip()
  } else if (docking.engaged) {
    docking.update(dt, flight)
    input.stick.x = input.stick.y = 0 // so the ship does not swerve when released
  } else {
    const controls = input.read()
    // Raiders jam the boost. Otherwise running away would always work.
    if (combat.active) controls.boost = false
    flight.update(dt, controls)
  }
  asteroids.update(dt)
  if (!docking.docked && !defence.destroyed) {
    const impact = collide(dt, flight, before, solids())
    if (impact > 4 && now - lastImpact > 120) {
      lastImpact = now
      sound.play((sounds) => sounds.impact(impact))
    }
  }
  if (docking.docked !== wasDocked) {
    wasDocked = docking.docked
    sound.play((sounds) => (wasDocked ? sounds.docked() : sounds.undocked()))
  }
  const alive = !defence.destroyed
  combat.update(dt, flight, before, camera.position, docking.engaged || !alive, asteroids.rocks, station.solids)
  if (alive && defence.destroyed) loseShip()
  mining.update(dt, flight, input.isMining(), !docking.engaged && !defence.destroyed, camera.position, station.solids)
  miners.update(dt, flight, station.solids)
  const { x, y, z } = flight.acceleration
  sound.play((sounds) =>
    sounds.update({
      power: docking.docked ? 0 : flight.power,
      speed: flight.velocity.length(),
      thrusters: Math.hypot(x, y, Math.min(z, 0)) / 60,
      beam: !mining.firing ? 'off' : mining.target ? 'cutting' : 'missing',
      damage: mining.target?.rock.damage ?? 0,
      lock: combat.missiles.target ? combat.missiles.progress : 0,
    }),
  )
  docking.animate(now / 1000, flight)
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
  reveal(camera, ship.position, solids())
  asteroids.show(camera)
  mining.show(dt, camera, ship, renderer.domElement.height)
  combatView.show(dt, now / 1000, camera, renderer.domElement.height)
  miners.show(now / 1000, camera)
  dust.update(camera, flight.velocity)
  hud.update(flight, camera, docking, mining, cargo, combat, defence, miners.miners, input.stick, input.isFlying())
  clouds.render(camera, ship, flight.power)
  renderer.render(scene, camera)
})

station.load(scene.environment).catch((error) => {
  console.error(error)
  app.append('Could not load the station. If you use Git LFS, run "git lfs pull".')
})

combatView.load(scene.environment).catch((error) => {
  console.error(error)
  app.append('Could not load the raiders. If you use Git LFS, run "git lfs pull".')
})

miners.load(scene.environment).catch((error) => {
  console.error(error)
  app.append('Could not load the miners. If you use Git LFS, run "git lfs pull".')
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
