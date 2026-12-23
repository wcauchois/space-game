import { type PerspectiveCamera, Vector3 } from 'three'
import type { Flight } from './flight.ts'

const STICK_RADIUS = 90 // pixels on screen at full deflection

const markup = `
  <div class="nose"></div>
  <div class="drift"></div>
  <div class="ring"></div>
  <div class="stick"></div>
  <div class="readout">
    <div><b class="speed">0</b> m/s</div>
    <div class="bar"><i></i></div>
    <div>Limit <span class="limit"></span></div>
    <div class="mode"></div>
  </div>
  <div class="help">
    <h1>Click to fly</h1>
    <dl>
      <dt>Mouse</dt><dd>Pitch and yaw</dd>
      <dt>W / S</dt><dd>Forward / reverse</dd>
      <dt>A / D</dt><dd>Strafe left / right</dd>
      <dt>Space / C</dt><dd>Strafe up / down</dd>
      <dt>Q / E</dt><dd>Roll</dd>
      <dt>Shift</dt><dd>Boost</dd>
      <dt>X</dt><dd>Space brake</dd>
      <dt>V</dt><dd>Coupled / decoupled</dd>
      <dt>Wheel</dt><dd>Speed limit</dd>
      <dt>Z + mouse</dt><dd>Look around</dd>
      <dt>Z + wheel</dt><dd>Camera distance</dd>
      <dt>Esc</dt><dd>Release mouse</dd>
    </dl>
  </div>
`

export function createHud(parent: HTMLElement) {
  const root = document.createElement('div')
  root.className = 'hud'
  root.innerHTML = markup
  parent.append(root)
  const find = (selector: string) => root.querySelector<HTMLElement>(selector)!
  const nose = find('.nose')
  const drift = find('.drift')
  const stickDot = find('.stick')
  const speed = find('.speed')
  const bar = find('.bar i')
  const limit = find('.limit')
  const mode = find('.mode')
  const point = new Vector3()

  // Place a marker on something far away in the given world direction.
  function mark(element: HTMLElement, direction: Vector3, camera: PerspectiveCamera) {
    point.copy(direction).multiplyScalar(1000).add(camera.position).project(camera)
    element.hidden = point.z > 1
    const x = (point.x * 0.5 + 0.5) * parent.clientWidth
    const y = (-point.y * 0.5 + 0.5) * parent.clientHeight
    element.style.transform = `translate(${x}px, ${y}px)`
  }

  const direction = new Vector3()
  return {
    update(
      flight: Flight,
      camera: PerspectiveCamera,
      stick: { x: number; y: number },
      flying: boolean,
    ) {
      root.classList.toggle('flying', flying)
      const metres = flight.velocity.length()
      speed.textContent = metres.toFixed(0)
      bar.style.width = `${Math.min(metres / flight.speedLimit, 1) * 100}%`
      limit.textContent = flight.speedLimit.toFixed(0)
      mode.textContent = flight.coupled ? 'Coupled' : 'Decoupled'
      root.classList.toggle('decoupled', !flight.coupled)

      mark(nose, direction.set(0, 0, 1).applyQuaternion(flight.rotation), camera)
      if (metres > 2) mark(drift, direction.copy(flight.velocity).normalize(), camera)
      else drift.hidden = true
      stickDot.style.transform = `translate(${stick.x * STICK_RADIUS}px, ${-stick.y * STICK_RADIUS}px)`
    },
  }
}
