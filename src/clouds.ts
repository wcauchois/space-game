import * as THREE from 'three'
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js'

/** Cloud pixels per CSS pixel. The main cost control: work grows with its square. */
const RESOLUTION = 0.5
const NOISE_SIZE = 96
/** The cloud field repeats after this many metres. */
const PERIOD = 6000
/** Where in the field the flight begins, picked for the opening view. */
const START = new THREE.Vector3(4500, 3600, 4100)
/** Towards the rising star painted in nebula.webp. */
const STAR = new THREE.Vector3(-0.7737, 0.0969, -0.6263).normalize()

const SHIP_RADIUS = 17
const BACKDROP = 0.99999 // depth just in front of the painted sky

const screenVertex = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`

// Tileable noise, rendered once into the slices of a 3D texture.
// R: billowy shapes, G: fine cells, BA: smooth noise for warping and colour.
const noiseFragment = /* glsl */ `
  uniform float uSlice;
  varying vec2 vUv;

  vec3 hash(vec3 p, float period) {
    uvec3 q = uvec3(ivec3(mod(p, period))) * uvec3(1597334673u, 3812015801u, 2798796415u);
    uint n = (q.x ^ q.y ^ q.z) * 1597334673u;
    uvec3 r = n * uvec3(1597334673u, 3812015801u, 2798796415u);
    r = (r ^ (r >> 15u)) * 2246822519u;
    r ^= r >> 13u;
    return vec3(r) / 4294967295.0;
  }

  float gradient(vec3 p, float period) {
    vec3 cell = floor(p), f = fract(p), u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    float sum = 0.0;
    for (int i = 0; i < 8; i++) {
      vec3 corner = vec3(i & 1, (i >> 1) & 1, (i >> 2) & 1);
      vec3 weight = mix(1.0 - u, u, corner);
      sum += dot(hash(cell + corner, period) * 2.0 - 1.0, f - corner) * weight.x * weight.y * weight.z;
    }
    return sum;
  }

  float cells(vec3 p, float period) {
    vec3 cell = floor(p), f = fract(p);
    float nearest = 1.0;
    for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) for (int z = -1; z <= 1; z++) {
      vec3 o = vec3(x, y, z);
      vec3 d = o + hash(cell + o, period) - f;
      nearest = min(nearest, dot(d, d));
    }
    return 1.0 - sqrt(nearest);
  }

  float smoothNoise(vec3 p, float period) {
    float sum = 0.0, amplitude = 0.6;
    for (int i = 0; i < 4; i++) {
      sum += gradient(p * period, period) * amplitude;
      period *= 2.0;
      amplitude *= 0.5;
    }
    return clamp(sum + 0.5, 0.0, 1.0);
  }

  float cellNoise(vec3 p, float period) {
    return cells(p * period, period) * 0.6 + cells(p * period * 2.0, period * 2.0) * 0.27
         + cells(p * period * 4.0, period * 4.0) * 0.13;
  }

  void main() {
    vec3 p = vec3(vUv, uSlice);
    float billow = cellNoise(p, 4.0);
    float body = smoothNoise(p, 4.0);
    gl_FragColor = vec4(
      clamp(mix(body, billow, 0.45) * 1.25 - 0.1, 0.0, 1.0),
      cellNoise(p, 7.0),
      smoothNoise(p + 0.37, 3.0),
      smoothNoise(p.zxy + 0.71, 3.0)
    );
  }
`

const marchFragment = /* glsl */ `
  // The ray in three parts, cut at the ship and inside the clearing.
  layout(location = 0) out vec4 outNear;
  layout(location = 1) out vec4 outMiddle;
  layout(location = 2) out vec4 outFar;
  in vec2 vUv;

  uniform sampler3D uNoise;
  uniform mat4 uInverseProjection;
  uniform mat3 uCameraRotation;
  uniform vec3 uCamera;        // wrapped to the period
  uniform vec3 uFromStart;     // camera relative to where the flight began
  uniform float uShipDistance;
  uniform vec3 uClearingStart; // relative to where the flight began
  uniform vec3 uClearingEnd;
  uniform vec3 uEngine;        // relative to the camera
  uniform float uPower;
  uniform vec3 uStar;

  const int STEPS = 84;
  const float RANGE = 2800.0;
  const float PERIOD = ${PERIOD.toFixed(1)};

  float clearingDistance(vec3 p) {
    vec3 along = uClearingEnd - uClearingStart, from = p - uClearingStart;
    return length(from - along * clamp(dot(from, along) / dot(along, along), 0.0, 1.0));
  }

  // How far along the ray it passes closest to the middle of the clearing.
  float clearingCut(vec3 ray) {
    vec3 along = uClearingEnd - uClearingStart, from = uFromStart - uClearingStart;
    float b = dot(ray, along), d = dot(ray, from);
    float s = (dot(along, from) - d * b) / max(dot(along, along) - b * b, 1.0);
    return clamp(s, 0.0, 1.0) * b - d;
  }

  // Broad banks with open space between them. Cheap, so it also skips empty space.
  float bank(vec3 p, vec3 fromStart, out vec4 broad) {
    broad = textureLod(uNoise, p / PERIOD, 0.0);
    // The clearing holds everything solid but the ship, and no cloud. So any one cut
    // inside it is right for all of them, whatever their distance.
    float clearing = smoothstep(450.0, 1000.0, length(fromStart))
                   * smoothstep(430.0, 850.0, clearingDistance(fromStart));
    return smoothstep(0.545, 0.70, broad.r) * clearing;
  }

  float shape(vec3 p, float amount, vec4 broad) {
    vec3 q = p / PERIOD + (broad.gba - 0.5) * 0.035;
    return amount - (1.0 - textureLod(uNoise, q * 5.0, 0.0).r) * 1.12;
  }

  float density(vec3 p, float amount, vec4 broad, float range) {
    float d = shape(p, amount, broad);
    if (d <= 0.0) return 0.0;
    vec3 q = p / PERIOD + (broad.bga - 0.5) * 0.02;
    float wisps = textureLod(uNoise, q * 17.0, 0.0).g * 0.65 + textureLod(uNoise, q * 43.0, 0.0).g * 0.35;
    d -= (1.0 - wisps) * 0.62 * (1.0 - d);
    if (range < 260.0) {
      float fine = textureLod(uNoise, p / PERIOD * 83.0, 0.0).g;
      d -= (1.0 - fine) * 0.38 * (1.0 - smoothstep(120.0, 260.0, range));
    }
    return clamp(d * 4.0, 0.0, 1.0);
  }

  // How much starlight reaches p.
  float starlight(vec3 p, vec3 fromStart) {
    float depth = 0.0, reach = 28.0;
    for (int i = 0; i < 3; i++) {
      vec4 broad;
      vec3 o = uStar * reach;
      float amount = bank(p + o, fromStart + o, broad);
      if (amount > 0.0) depth += max(shape(p + o, amount, broad), 0.0) * reach;
      reach *= 2.3;
    }
    // Second term fakes light scattered many times, so thick cloud is not black.
    return exp(-depth * 0.026) * 0.75 + exp(-depth * 0.005) * 0.25;
  }

  void main() {
    vec3 view = normalize((uInverseProjection * vec4(vUv * 2.0 - 1.0, 1.0, 1.0)).xyz);
    vec3 ray = uCameraRotation * view;

    float facing = dot(ray, uStar);
    float g = 0.62;
    float halo = (1.0 - g * g) / pow(1.0 + g * g - 2.0 * g * facing, 1.5);
    float phase = 0.85 + 0.32 * min(halo, 5.0);

    vec3 color = vec3(0.0);
    float clear = 1.0; // transmittance of the current part
    float total = 1.0; // and of the whole ray
    float cut = max(clearingCut(ray), uShipDistance);
    vec4 parts[3] = vec4[3](vec4(0.0), vec4(0.0), vec4(0.0));
    int part = 0;

    // Offset each pixel's steps so banding becomes fine grain, which the upscale hides.
    float dither = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
    float t = 4.0 * dither;
    for (int i = 0; i < STEPS; i++) {
      while (part < 2 && t > (part == 0 ? uShipDistance : cut)) {
        parts[part++] = vec4(color, 1.0 - clear);
        color = vec3(0.0);
        clear = 1.0;
      }
      if (t > RANGE || total < 0.015) break;

      float stride = 4.0 + t * 0.045;
      vec3 p = uCamera + ray * t;
      vec3 fromStart = uFromStart + ray * t;
      vec4 broad;
      float amount = bank(p, fromStart, broad);
      if (amount <= 0.0) {
        t += stride * 1.5;
        continue;
      }
      float d = density(p, amount, broad, t);
      if (d > 0.004) {
        d *= 1.0 - smoothstep(RANGE * 0.55, RANGE, t);
        float light = starlight(p, fromStart);

        // Colours match the painted backdrop: amber, with rose and olive regions.
        float rose = smoothstep(0.50, 0.68, broad.b);
        float olive = smoothstep(0.52, 0.70, broad.a) * (1.0 - rose);
        vec3 lit = mix(vec3(1.0, 0.66, 0.34), vec3(1.0, 0.48, 0.55), rose);
        lit = mix(lit, vec3(0.80, 0.80, 0.48), olive);
        vec3 shade = mix(vec3(0.24, 0.11, 0.07), vec3(0.20, 0.07, 0.17), rose);
        shade = mix(shade, vec3(0.13, 0.15, 0.08), olive);

        vec3 glow = lit * light * phase + shade * (0.75 + 0.5 * (1.0 - d));
        // The exhaust lights up any cloud the ship is flying through.
        vec3 toEngine = ray * t - uEngine;
        glow += vec3(0.42, 0.45, 1.0) * (0.2 + uPower) * 0.55 / (1.0 + dot(toEngine, toEngine) / 260.0);

        float passes = exp(-d * stride * 0.014);
        color += clear * (1.0 - passes) * glow;
        clear *= passes;
        total *= passes;
      }
      t += stride;
    }
    parts[part] = vec4(color, 1.0 - clear);
    outNear = parts[0];
    outMiddle = parts[1];
    outFar = parts[2];
  }
`

const layerVertex = /* glsl */ `
  uniform float uDepth;
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, uDepth, 1.0);
  }
`

const layerFragment = /* glsl */ `
  uniform sampler2D uClouds;
  uniform vec2 uTexel;
  varying vec2 vUv;
  void main() {
    // Small tent blur: smooths the low resolution and removes the dither grain.
    vec4 sum = texture2D(uClouds, vUv) * 4.0;
    for (int i = 0; i < 4; i++) {
      vec2 side = vec2(i < 2 ? float(i * 2 - 1) : 0.0, i < 2 ? 0.0 : float(i * 2 - 5));
      vec2 corner = vec2(float((i & 1) * 2 - 1), float((i >> 1) * 2 - 1));
      sum += texture2D(uClouds, vUv + side * uTexel) * 2.0;
      sum += texture2D(uClouds, vUv + corner * uTexel);
    }
    gl_FragColor = sum / 16.0;
  }
`

function createNoise(renderer: THREE.WebGLRenderer) {
  const target = new THREE.WebGL3DRenderTarget(NOISE_SIZE, NOISE_SIZE, NOISE_SIZE, {
    depthBuffer: false,
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
    wrapS: THREE.RepeatWrapping,
    wrapT: THREE.RepeatWrapping,
  })
  target.texture.wrapR = THREE.RepeatWrapping
  const uniforms = { uSlice: { value: 0 } }
  const quad = new FullScreenQuad(
    new THREE.ShaderMaterial({ uniforms, vertexShader: screenVertex, fragmentShader: noiseFragment }),
  )
  for (let slice = 0; slice < NOISE_SIZE; slice++) {
    uniforms.uSlice.value = (slice + 0.5) / NOISE_SIZE
    renderer.setRenderTarget(target, slice)
    quad.render(renderer)
  }
  renderer.setRenderTarget(null)
  quad.material.dispose()
  quad.dispose()
  return target.texture
}

/**
 * Volumetric clouds. Each frame `render` marches them into three small images: up to the
 * ship, from there to the clearing, and everything beyond. `object` draws them back to
 * front, each at a depth just behind the thing it covers, so the depth buffer hides the
 * parts that are out of sight. That keeps solid outlines sharp even though the clouds
 * are low resolution. `clearing` is the middle line of a tunnel free of cloud, 430 m in
 * radius: put solid things in there, or they will not be hidden properly.
 */
export function createClouds(renderer: THREE.WebGLRenderer, clearing: THREE.Line3) {
  const target = new THREE.WebGLRenderTarget(1, 1, {
    count: 3,
    type: THREE.HalfFloatType,
    depthBuffer: false,
  })
  const uniforms = {
    uNoise: { value: createNoise(renderer) },
    uInverseProjection: { value: new THREE.Matrix4() },
    uCameraRotation: { value: new THREE.Matrix3() },
    uCamera: { value: new THREE.Vector3() },
    uFromStart: { value: new THREE.Vector3() },
    uShipDistance: { value: 0 },
    uClearingStart: { value: clearing.start },
    uClearingEnd: { value: clearing.end },
    uEngine: { value: new THREE.Vector3() },
    uPower: { value: 0 },
    uStar: { value: STAR },
  }
  const march = new FullScreenQuad(
    new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      uniforms,
      vertexShader: screenVertex.replace('varying', 'out'),
      fragmentShader: marchFragment,
      depthTest: false,
      depthWrite: false,
    }),
  )

  const uTexel = { value: new THREE.Vector2() }
  const object = new THREE.Group()
  const layer = (texture: THREE.Texture, order: number) => {
    const uDepth = { value: BACKDROP }
    const mesh = new THREE.Mesh(
      new THREE.PlaneGeometry(2, 2),
      new THREE.ShaderMaterial({
        uniforms: { uClouds: { value: texture }, uTexel, uDepth },
        vertexShader: layerVertex,
        fragmentShader: layerFragment,
        transparent: true,
        premultipliedAlpha: true,
        depthWrite: false,
      }),
    )
    mesh.frustumCulled = false
    mesh.renderOrder = order // all before the exhaust and dust
    object.add(mesh)
    return uDepth
  }
  layer(target.textures[2], -3)
  const middleDepth = layer(target.textures[1], -2)
  layer(target.textures[0], -1).value = -1 // over everything
  const point = new THREE.Vector3()

  return {
    object,
    /** Tiling 3D noise, for other shaders to share. */
    noise: uniforms.uNoise.value,
    resize(width: number, height: number) {
      target.setSize(Math.ceil(width * RESOLUTION), Math.ceil(height * RESOLUTION))
      uTexel.value.set(1 / target.width, 1 / target.height)
    },
    render(camera: THREE.PerspectiveCamera, ship: THREE.Object3D, power: number) {
      const { x, y, z } = camera.position
      uniforms.uInverseProjection.value.copy(camera.projectionMatrixInverse)
      uniforms.uCameraRotation.value.setFromMatrix4(camera.matrixWorld)
      // Wrap here, in double precision, so clouds stay steady far from the start.
      uniforms.uCamera.value.set(
        (x + START.x) % PERIOD,
        (y + START.y) % PERIOD,
        (z + START.z) % PERIOD,
      )
      uniforms.uFromStart.value.copy(camera.position)
      uniforms.uShipDistance.value = camera.position.distanceTo(ship.position)
      const behindShip = -point.copy(ship.position).applyMatrix4(camera.matrixWorldInverse).z + SHIP_RADIUS
      middleDepth.value = point.set(0, 0, -behindShip).applyMatrix4(camera.projectionMatrix).z
      uniforms.uEngine.value
        .set(0, 1.5, -14)
        .applyQuaternion(ship.quaternion)
        .add(ship.position)
        .sub(camera.position)
      uniforms.uPower.value = power
      renderer.setRenderTarget(target)
      march.render(renderer)
      renderer.setRenderTarget(null)
    },
  }
}
