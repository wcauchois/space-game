import type { Controls } from './flight.ts'

const DEADZONE = 0.06
const STICK_RANGE = 260 // pixels of mouse travel for full deflection
const WHEEL_STEP = 80 // pixels of scrolling per speed limit step
const FLIGHT_KEYS = new Set([
  'KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'KeyC', 'KeyX', 'KeyZ',
  'Space', 'ShiftLeft', 'ShiftRight',
])

interface Events {
  toggleCoupled(): void
  dock(): void
  sell(): void
  buy(number: number): void // counting from 1
  repair(): void
  toggleMute(): void
  fire(): void
  changeLimit(steps: number): void
  zoom(pixels: number): void
}

/**
 * Keyboard and mouse. The mouse drives a virtual joystick: it stays where it is left,
 * so the ship keeps turning until the stick is moved back to the centre.
 */
export function createInput(element: HTMLElement, events: Events) {
  const keys = new Set<string>()
  const stick = { x: 0, y: 0 } // right, up
  const look = { yaw: 0, pitch: 0 } // free look, radians
  // Embedded browsers can refuse pointer lock. Then the stick follows the visible cursor.
  let cursorSteering = false
  let mining = false
  const isLocked = () => document.pointerLockElement === element
  const isFlying = () => isLocked() || cursorSteering
  const isFreeLook = () => keys.has('KeyZ')

  function release() {
    keys.clear()
    mining = false
    cursorSteering = false
    stick.x = stick.y = 0
  }

  element.addEventListener('click', () => {
    if (isFlying()) return
    // Older browsers return nothing and only fire pointerlockerror.
    void Promise.resolve(element.requestPointerLock()).catch(() => {
      cursorSteering = true
    })
  })
  document.addEventListener('pointerlockerror', () => {
    cursorSteering = true
  })
  document.addEventListener('pointerlockchange', () => {
    if (!isLocked()) release()
  })
  window.addEventListener('blur', release)

  window.addEventListener('keydown', (event) => {
    if (event.metaKey || event.ctrlKey || event.altKey) return
    if (event.code === 'Escape') release()
    if (event.code === 'KeyV' && !event.repeat) events.toggleCoupled()
    if (event.code === 'KeyF' && !event.repeat) events.dock()
    if (event.code === 'KeyR' && !event.repeat) events.sell()
    if (event.code === 'KeyT' && !event.repeat) events.repair()
    if (event.code === 'KeyM' && !event.repeat) events.toggleMute()
    const digit = /^Digit([1-9])$/.exec(event.code)
    if (digit && !event.repeat) events.buy(Number(digit[1]))
    if (!FLIGHT_KEYS.has(event.code)) return
    event.preventDefault()
    keys.add(event.code)
  })
  window.addEventListener('keyup', (event) => {
    keys.delete(event.code)
  })

  // The click that starts the flight comes too early to fire: isFlying is still false.
  element.addEventListener('mousedown', (event) => {
    if (event.button === 0 && isFlying()) mining = true
    if (event.button === 2 && isFlying()) events.fire()
  })
  element.addEventListener('contextmenu', (event) => event.preventDefault())
  document.addEventListener('mouseup', (event) => {
    if (event.button === 0) mining = false
  })

  document.addEventListener('mousemove', (event) => {
    if (!isFlying()) return
    if (isFreeLook()) {
      look.yaw -= event.movementX * 0.004
      look.pitch = Math.max(-1.4, Math.min(1.4, look.pitch + event.movementY * 0.004))
      return
    }
    if (cursorSteering) {
      const box = element.getBoundingClientRect()
      stick.x = (event.clientX - box.left - box.width / 2) / STICK_RANGE
      stick.y = -(event.clientY - box.top - box.height / 2) / STICK_RANGE
    } else {
      stick.x += event.movementX / STICK_RANGE
      stick.y -= event.movementY / STICK_RANGE
    }
    const length = Math.hypot(stick.x, stick.y)
    if (length > 1) {
      stick.x /= length
      stick.y /= length
    }
  })
  let scrolled = 0
  element.addEventListener(
    'wheel',
    (event) => {
      event.preventDefault()
      const pixels =
        event.deltaMode === WheelEvent.DOM_DELTA_PIXEL ? event.deltaY : event.deltaY * 30
      if (isFreeLook()) {
        events.zoom(pixels)
        return
      }
      // Trackpads send many small deltas, so count distance rather than events.
      scrolled += pixels
      const steps = Math.trunc(scrolled / WHEEL_STEP)
      scrolled -= steps * WHEEL_STEP
      if (steps !== 0) events.changeLimit(-steps)
    },
    { passive: false },
  )

  const axis = (positive: string, negative: string) =>
    Number(keys.has(positive)) - Number(keys.has(negative))

  // Fine control near the centre, full authority at the edge.
  function deflection(value: number) {
    const amount = Math.max(Math.abs(value) - DEADZONE, 0) / (1 - DEADZONE)
    return Math.sign(value) * amount ** 1.5
  }

  return {
    stick,
    look,
    isFreeLook,
    isFlying,
    isMining: () => mining,
    read(): Controls {
      return {
        forward: axis('KeyW', 'KeyS'),
        right: axis('KeyD', 'KeyA'),
        up: axis('Space', 'KeyC'),
        pitch: deflection(stick.y),
        yaw: deflection(stick.x),
        roll: axis('KeyE', 'KeyQ'),
        boost: keys.has('ShiftLeft') || keys.has('ShiftRight'),
        brake: keys.has('KeyX'),
      }
    },
  }
}
