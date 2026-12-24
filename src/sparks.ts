import * as THREE from 'three'

/** Material settings for things that shine. */
export const glow = { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }

/** Short-lived glowing points, for sparks, trails and bursts. */
export function createSparks(max: number) {
  const position = new THREE.BufferAttribute(new Float32Array(max * 3), 3)
  const colour = new THREE.BufferAttribute(new Float32Array(max * 3), 3)
  const size = new THREE.BufferAttribute(new Float32Array(max), 1)
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', position)
  geometry.setAttribute('colour', colour)
  geometry.setAttribute('size', size)
  const uniforms = { uPixels: { value: 1 } }
  const object = new THREE.Points(
    geometry,
    new THREE.ShaderMaterial({
      ...glow,
      uniforms,
      vertexShader: /* glsl */ `
        attribute vec3 colour;
        attribute float size;
        uniform float uPixels;
        varying vec3 vColour;
        void main() {
          vColour = colour;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = size > 0.0 ? clamp(size * uPixels / gl_Position.w, 2.0, 400.0) : 0.0;
        }`,
      fragmentShader: /* glsl */ `
        varying vec3 vColour;
        void main() {
          float d = length(gl_PointCoord - 0.5) * 2.0;
          gl_FragColor = vec4(vColour * pow(max(1.0 - d, 0.0), 1.6), 1.0);
        }`,
    }),
  )
  object.frustumCulled = false
  const sparks = Array.from({ length: max }, () => ({
    velocity: new THREE.Vector3(),
    colour: new THREE.Color(),
    size: 0,
    age: 1,
    life: 1,
  }))
  let next = 0

  return {
    object,
    emit(at: THREE.Vector3, velocity: THREE.Vector3, tint: THREE.Color, metres: number, life: number) {
      const spark = sparks[next]
      spark.velocity.copy(velocity)
      spark.colour.copy(tint)
      spark.size = metres
      spark.age = 0
      spark.life = life
      position.setXYZ(next, at.x, at.y, at.z)
      next = (next + 1) % max
    },
    update(dt: number, pixels: number) {
      uniforms.uPixels.value = pixels
      sparks.forEach((spark, i) => {
        spark.age += dt
        const left = 1 - spark.age / spark.life
        if (left <= 0) {
          size.setX(i, 0)
          return
        }
        const { velocity: v, colour: c } = spark
        position.setXYZ(i, position.getX(i) + v.x * dt, position.getY(i) + v.y * dt, position.getZ(i) + v.z * dt)
        colour.setXYZ(i, c.r * left, c.g * left, c.b * left)
        size.setX(i, spark.size * (1.4 - 0.4 * left))
      })
      position.needsUpdate = colour.needsUpdate = size.needsUpdate = true
    },
  }
}
