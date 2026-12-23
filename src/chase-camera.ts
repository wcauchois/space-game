import { Euler, MathUtils, PerspectiveCamera, Quaternion, Vector3 } from 'three'
import { BOOST_SPEED, type Flight } from './flight.ts'

const HEIGHT = 8
const DISTANCE = 36
const FOV = 52
// Cameras look down -Z but the ship's nose is +Z.
const TURN_AROUND = new Quaternion(0, 1, 0, 0)

/** Follows from behind. It lags the ship's turns and thrust so manoeuvres have weight. */
export function createChaseCamera(flight: Flight) {
  const camera = new PerspectiveCamera(FOV, 1, 0.5, 5000)
  const heading = flight.rotation.clone()
  const sway = new Vector3()
  const offset = new Vector3()
  const orbit = new Quaternion()
  const angles = new Euler(0, 0, 0, 'YXZ')

  return {
    camera,
    update(dt: number, look: { yaw: number; pitch: number }) {
      heading.slerp(flight.rotation, 1 - Math.exp(-5 * dt))

      // Thrust pushes the ship away from the camera; sideways thrust swings it across.
      const { acceleration } = flight
      sway.x = MathUtils.damp(sway.x, MathUtils.clamp(acceleration.x * -0.05, -4, 4), 3, dt)
      sway.y = MathUtils.damp(sway.y, MathUtils.clamp(acceleration.y * -0.05, -3, 3), 3, dt)
      sway.z = MathUtils.damp(sway.z, MathUtils.clamp(acceleration.z * -0.07, -10, 4), 2.5, dt)

      // Stand further back in narrow windows so the whole ship still fits.
      const distance = DISTANCE * Math.max(1, 1.15 / camera.aspect)
      orbit.setFromEuler(angles.set(look.pitch, look.yaw, 0)).premultiply(heading)
      offset.set(0, HEIGHT, -distance).add(sway).applyQuaternion(orbit)
      camera.position.copy(flight.position).add(offset)
      camera.quaternion.copy(orbit).multiply(TURN_AROUND)

      const rush = Math.min(flight.velocity.length() / BOOST_SPEED, 1)
      camera.fov = MathUtils.damp(camera.fov, FOV + 18 * rush, 4, dt)
      camera.updateProjectionMatrix()
      camera.updateMatrixWorld()
    },
  }
}
