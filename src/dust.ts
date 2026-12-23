import * as THREE from 'three'

const COUNT = 2600
const BOX = 260 // metres; the box follows the camera and its contents wrap around

const vertexShader = /* glsl */ `
  uniform vec3 uCamera;   // camera position, wrapped to the box
  uniform vec3 uVelocity; // metres per second
  uniform float uAspect;
  attribute vec3 aHome;
  varying vec2 vUv;
  varying float vAlpha;

  void main() {
    const float box = float(${BOX});
    vec3 offset = mod(aHome * box - uCamera + box * 0.5, box) - box * 0.5;
    vec3 head = mat3(viewMatrix) * offset;
    vec3 tail = head + mat3(viewMatrix) * uVelocity * 0.022;
    vUv = position.xy;

    float range = length(offset);
    vAlpha = smoothstep(box * 0.5, box * 0.3, range) * smoothstep(8.0, 25.0, range) * 0.7;
    if (head.z > -1.0 || tail.z > -1.0) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0); // behind the camera
      return;
    }

    vec4 a = projectionMatrix * vec4(head, 1.0);
    vec4 b = projectionMatrix * vec4(tail, 1.0);
    vec2 motion = (b.xy / b.w - a.xy / a.w) * vec2(uAspect, 1.0);
    float streak = length(motion);
    vec2 along = streak > 1e-5 ? motion / streak : vec2(0.0, 1.0);
    vec2 across = vec2(-along.y, along.x);
    float size = max(0.10 / -head.z, 0.0016);
    vec4 end = position.y > 0.0 ? b : a;
    vec2 corner = (across * position.x + along * position.y) * size / vec2(uAspect, 1.0);
    gl_Position = vec4(end.xy + corner * end.w, end.zw);
    vAlpha *= mix(1.0, 0.45, smoothstep(0.0, 0.3, streak));
  }
`

const fragmentShader = /* glsl */ `
  varying vec2 vUv;
  varying float vAlpha;
  void main() {
    float edge = 1.0 - vUv.x * vUv.x;
    gl_FragColor = vec4(vec3(1.0, 0.93, 0.82) * edge * vAlpha, 1.0);
  }
`

/** Dust motes around the camera. They are the only nearby reference for speed and drift. */
export function createDust() {
  const geometry = new THREE.InstancedBufferGeometry()
  geometry.setAttribute(
    'position',
    new THREE.Float32BufferAttribute([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0], 3),
  )
  geometry.setIndex([0, 1, 2, 0, 2, 3])
  const homes = Float32Array.from({ length: COUNT * 3 }, Math.random)
  geometry.setAttribute('aHome', new THREE.InstancedBufferAttribute(homes, 3))
  geometry.instanceCount = COUNT

  const uniforms = {
    uCamera: { value: new THREE.Vector3() },
    uVelocity: { value: new THREE.Vector3() },
    uAspect: { value: 1 },
  }
  const object = new THREE.Mesh(
    geometry,
    new THREE.ShaderMaterial({
      uniforms,
      vertexShader,
      fragmentShader,
      blending: THREE.AdditiveBlending,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
    }),
  )
  object.frustumCulled = false

  return {
    object,
    update(camera: THREE.PerspectiveCamera, velocity: THREE.Vector3) {
      // Wrap here, in double precision, so dust stays steady far from the origin.
      const { x, y, z } = camera.position
      uniforms.uCamera.value.set(x % BOX, y % BOX, z % BOX)
      uniforms.uVelocity.value.copy(velocity)
      uniforms.uAspect.value = camera.aspect
    },
  }
}
