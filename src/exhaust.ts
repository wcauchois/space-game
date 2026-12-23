import * as THREE from 'three'

// Nozzle openings in spaceship.glb space (nose is +Z, so exhaust flows towards -Z).
const NOZZLES = [-5.4, 5.4].flatMap((x) => [
  { position: new THREE.Vector3(x, 2.84, -10.1), radius: 1.05 },
  { position: new THREE.Vector3(x - 1.4, 0.44, -9.0), radius: 0.7 },
  { position: new THREE.Vector3(x + 1.4, 0.44, -9.0), radius: 0.7 },
])

const PLASMA_PER_NOZZLE = 900
const SPARKS_PER_NOZZLE = 130

// Every particle is a quad whose whole flight is computed from its seed and the
// clock, so nothing is simulated or uploaded per frame.
const particleVertex = /* glsl */ `
  uniform float uTime;
  uniform float uPower;
  attribute vec4 aNozzle; // xyz, radius
  attribute vec4 aSeed;
  attribute float aSpark;
  varying vec2 vUv;
  varying vec3 vColor;

  float hash(float n) { return fract(sin(n) * 43758.5453); }

  vec3 flight(float age, vec4 r) {
    float radius = aNozzle.w;
    float reach = radius * mix(mix(7.0, 15.0, r.z * r.z), mix(14.0, 30.0, r.z), aSpark);
    reach *= mix(0.3, 1.0, uPower);
    float z = reach * age;

    // Pinch just behind the nozzle, then billow out.
    float pinch = mix(1.0, 0.5, smoothstep(0.0, 0.25, age));
    float spread = pinch + age * age * mix(1.3, 3.5, aSpark);
    float angle = r.x * 6.2832 + age * mix(2.5, 5.0, r.w);
    vec2 offset = vec2(cos(angle), sin(angle)) * sqrt(r.y) * radius * 0.8 * spread;

    // Turbulence that travels downstream with the flow.
    float phase = z * 1.1 / radius - uTime * 7.0 + aNozzle.x;
    vec2 swirl = vec2(sin(phase + r.y * 2.0), cos(phase * 0.83 + r.x * 2.0))
               + 0.5 * vec2(sin(phase * 2.3 + r.w * 6.0), cos(phase * 2.1 + r.z * 6.0));
    offset += swirl * radius * 0.42 * pow(age, 1.4) * mix(1.0, 1.6, aSpark);

    return aNozzle.xyz + vec3(offset, -z);
  }

  void main() {
    float life = mix(mix(0.45, 0.95, aSeed.x), mix(0.9, 2.0, aSeed.x), aSpark);
    float clock = uTime / life + aSeed.y;
    float age = fract(clock);
    float cycle = floor(mod(clock, 512.0)); // new random path each time round
    vec4 r = vec4(hash(aSeed.x * 91.7 + cycle), hash(aSeed.y * 57.3 + cycle * 1.7),
                  hash(aSeed.z * 73.1 + cycle * 2.3), hash(aSeed.w * 31.9 + cycle * 3.1));

    vec4 here = modelViewMatrix * vec4(flight(age, r), 1.0);
    vec4 before = modelViewMatrix * vec4(flight(max(age - mix(0.03, 0.025, aSpark), 0.0), r), 1.0);

    // Stretch the quad along its on-screen motion.
    vec2 motion = here.xy - before.xy;
    float speed = length(motion);
    vec2 along = speed > 1e-4 ? motion / speed : vec2(0.0, 1.0);
    vec2 across = vec2(-along.y, along.x);
    float size = aNozzle.w * mix(mix(0.13, 0.42, age) * mix(0.6, 1.3, r.w), 0.035, aSpark);
    here.xy += across * position.x * size + along * position.y * (size + speed * 0.5);
    gl_Position = projectionMatrix * here;
    vUv = position.xy;

    vec3 plasma = mix(vec3(0.45, 0.85, 1.0), vec3(0.08, 0.5, 1.0), smoothstep(0.0, 0.2, age));
    plasma = mix(plasma, vec3(0.42, 0.16, 1.0), smoothstep(0.2, 0.55, age));
    plasma = mix(plasma, vec3(0.95, 0.12, 0.65), smoothstep(0.5, 0.95, age));
    vec3 spark = mix(vec3(1.0, 0.95, 0.75), vec3(1.0, 0.45, 0.12), age);
    float twinkle = 0.6 + 0.4 * sin(uTime * 40.0 * (0.5 + r.w) + r.x * 40.0);
    float fade = smoothstep(0.0, 0.04, age) * pow(1.0 - age, 1.6);
    vColor = mix(plasma * fade * mix(0.13, 0.42, smoothstep(0.0, 0.4, age)), spark * fade * twinkle * 1.3, aSpark);
    vColor *= mix(mix(0.3, 1.0, min(uPower, 1.0)), min(uPower, 1.0), aSpark);
  }
`

const particleFragment = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vColor;
  void main() {
    float glow = max(1.0 - dot(vUv, vUv), 0.0);
    gl_FragColor = vec4(vColor * glow * glow, 1.0);
  }
`

const flameVertex = /* glsl */ `
  varying float vAlong;
  varying vec3 vNormalView;
  varying vec3 vToCamera;
  uniform float uTime;
  uniform float uPower;
  void main() {
    vAlong = -position.z;
    vec3 p = position;
    p.xy *= 1.0 + 0.05 * sin(vAlong * 26.0 - uTime * 30.0);
    p.z *= mix(0.3, 1.0, uPower);
    p.z *= 1.0 + 0.06 * sin(uTime * 23.0) + 0.04 * sin(uTime * 41.0);
    vec4 view = modelViewMatrix * vec4(p, 1.0);
    vNormalView = normalMatrix * normal;
    vToCamera = -view.xyz;
    gl_Position = projectionMatrix * view;
  }
`

const flameFragment = /* glsl */ `
  varying float vAlong;
  varying vec3 vNormalView;
  varying vec3 vToCamera;
  uniform float uTime;
  uniform float uPower;
  void main() {
    // Brightest where we look straight through the flame, so its edges stay soft.
    float facing = pow(abs(dot(normalize(vNormalView), normalize(vToCamera))), 2.0);
    float diamonds = 0.55 + 0.45 * cos(vAlong * 34.0 - 0.6 * sin(uTime * 9.0));
    float fade = pow(1.0 - vAlong, 1.5) * smoothstep(0.0, 0.03, vAlong);
    vec3 color = mix(vec3(0.8, 0.97, 1.0), vec3(0.2, 0.45, 1.0), smoothstep(0.0, 0.7, vAlong));
    gl_FragColor = vec4(color * facing * fade * diamonds * mix(0.25, 0.5, min(uPower, 1.0)), 1.0);
  }
`

const additive = {
  blending: THREE.AdditiveBlending,
  transparent: true,
  depthWrite: false,
} satisfies THREE.ShaderMaterialParameters

function createParticles(uniforms: Record<string, THREE.IUniform<number>>) {
  const perNozzle = PLASMA_PER_NOZZLE + SPARKS_PER_NOZZLE
  const count = NOZZLES.length * perNozzle
  const nozzles = new Float32Array(count * 4)
  const seeds = Float32Array.from({ length: count * 4 }, Math.random)
  const sparks = new Float32Array(count)
  for (let i = 0; i < count; i++) {
    const { position, radius } = NOZZLES[Math.floor(i / perNozzle)]
    nozzles.set([position.x, position.y, position.z, radius], i * 4)
    sparks[i] = i % perNozzle < SPARKS_PER_NOZZLE ? 1 : 0
  }

  const geometry = new THREE.InstancedBufferGeometry()
  const quad = [-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0]
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(quad, 3))
  geometry.setIndex([0, 1, 2, 0, 2, 3])
  geometry.setAttribute('aNozzle', new THREE.InstancedBufferAttribute(nozzles, 4))
  geometry.setAttribute('aSeed', new THREE.InstancedBufferAttribute(seeds, 4))
  geometry.setAttribute('aSpark', new THREE.InstancedBufferAttribute(sparks, 1))
  geometry.instanceCount = count

  const particles = new THREE.Mesh(
    geometry,
    new THREE.ShaderMaterial({
      ...additive,
      uniforms,
      side: THREE.DoubleSide,
      vertexShader: particleVertex,
      fragmentShader: particleFragment,
    }),
  )
  particles.frustumCulled = false // the shader moves vertices outside the quad's bounds
  return particles
}

/** Engine exhaust for spaceship.glb. Add `object` to the ship and call `update` every frame. */
export function createExhaust() {
  const object = new THREE.Group()
  const uniforms = { uTime: { value: 0 }, uPower: { value: 0 } }
  object.add(createParticles(uniforms))

  // Unit cone from z = 0 (nozzle) to z = -1 (tip).
  const cone = new THREE.CylinderGeometry(0.12, 1, 1, 40, 24, true)
  cone.translate(0, 0.5, 0).rotateX(-Math.PI / 2)
  const flame = new THREE.ShaderMaterial({
    ...additive,
    uniforms,
    side: THREE.DoubleSide,
    vertexShader: flameVertex,
    fragmentShader: flameFragment,
  })
  for (const { position, radius } of NOZZLES) {
    const mesh = new THREE.Mesh(cone, flame)
    mesh.position.copy(position)
    mesh.scale.set(radius * 0.8, radius * 0.8, radius * 6.5)
    object.add(mesh)
  }

  // Light spilling onto the backs of the pods.
  const lights = [-5.4, 5.4].map((x) => {
    const light = new THREE.PointLight(0x5aa0ff, 0, 22)
    light.position.set(x, 1.6, -13)
    object.add(light)
    return light
  })

  return {
    object,
    /** `power` is 0 when idling, 1 at full thrust and more when boosting. */
    update(seconds: number, power: number) {
      uniforms.uTime.value = seconds
      uniforms.uPower.value = power
      lights.forEach((light, i) => {
        const flicker = 55 + 9 * Math.sin(seconds * 31 + i * 2) + 6 * Math.sin(seconds * 47 + i)
        light.intensity = flicker * (0.25 + 0.75 * power)
      })
    },
  }
}
