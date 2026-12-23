import * as THREE from 'three'
import { ImprovedNoise } from 'three/addons/math/ImprovedNoise.js'
import { mergeVertices } from 'three/addons/utils/BufferGeometryUtils.js'
import { MeshBVH } from 'three-mesh-bvh'
import { cutaway, type Solid } from './collision.ts'
import { STATION_POSITION } from './station.ts'

/** The belt runs from the station to here, straight across the opening view. */
export const BELT_END = new THREE.Vector3(-1720, -260, -640)
const BELT_RADIUS = 400 // the clearing in the clouds is a little wider than this
const STATION_GAP = 560

// How many rocks of each size: count, smallest and largest radius in metres.
const SIZES = [
  [14, 45, 90],
  [90, 16, 42],
  [260, 7, 16],
  [560, 2.5, 7],
]
const SHAPES = 6
// Level of detail: icosahedron subdivision, and the radius on screen (as a fraction of
// the screen's height) above which it is used.
const LEVELS = [
  { detail: 36, above: 0.3 },
  { detail: 16, above: 0.09 },
  { detail: 7, above: 0.025 },
  { detail: 3, above: 0 },
]
const SOLID_LEVEL = 1 // the one used for collisions
const TOP_SPEED = 90
const DRAG = 0.6 // knocked rocks slowly come to rest, so the belt stays put

interface Rock extends Solid {
  shape: number
  colour: THREE.Color
  distance: number // from the camera to the nearest it could reach
  axis: THREE.Vector3
  spin: number // radians per second
  loose: { velocity: THREE.Vector3; mass: number }
}

/** Repeatable random numbers, so the belt is the same on every visit. */
function createRandom(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const randomDirection = (random: () => number) => {
  const z = random() * 2 - 1
  const angle = random() * Math.PI * 2
  const r = Math.sqrt(1 - z * z)
  return new THREE.Vector3(r * Math.cos(angle), r * Math.sin(angle), z)
}

/** Moves points of a unit sphere onto a lumpy, cratered rock about one unit in radius. */
function createSculptor(random: () => number) {
  const noise = new ImprovedNoise()
  const seed = random() * 200
  const stretch = new THREE.Vector3(0.75 + random() * 0.5, 0.65 + random() * 0.4, 0.8 + random() * 0.5)
  const craters = Array.from({ length: 22 }, () => ({
    centre: randomDirection(random),
    radius: 0.1 + 0.42 * random() ** 2.5,
  }))
  // Flat faces, as if pieces had broken off.
  const cuts = Array.from({ length: 7 }, () => ({
    normal: randomDirection(random),
    distance: 0.78 + random() * 0.2,
  }))
  const at = (p: THREE.Vector3, f: number) => noise.noise(p.x * f + seed, p.y * f + seed, p.z * f - seed)

  return (p: THREE.Vector3) => {
    let radius = 1 + 0.42 * at(p, 1.1) + 0.22 * at(p, 2.3)
    for (const { normal, distance } of cuts) {
      const facing = p.dot(normal)
      if (facing > 0) radius = Math.min(radius, distance / facing + 0.06 * at(p, 4))
    }
    radius += 0.09 * (0.5 - Math.abs(at(p, 4.7))) + 0.035 * at(p, 10) + 0.016 * at(p, 23)
    for (const crater of craters) {
      const d = p.distanceTo(crater.centre) / crater.radius
      if (d > 1.5) continue
      const bowl = d < 1 ? (d * d - 1) * 0.24 : 0
      const rim = 0.07 * Math.exp(-(((d - 1) / 0.18) ** 2))
      radius += (bowl + rim) * crater.radius
    }
    p.multiplyScalar(radius).multiply(stretch)
  }
}

function createShapes(random: () => number) {
  const spheres = LEVELS.map(({ detail }) => {
    const sphere = new THREE.IcosahedronGeometry(1, detail)
    sphere.deleteAttribute('uv')
    sphere.deleteAttribute('normal')
    return mergeVertices(sphere)
  })
  const point = new THREE.Vector3()
  return Array.from({ length: SHAPES }, () => {
    const sculpt = createSculptor(random)
    const levels = spheres.map((sphere) => {
      const geometry = sphere.clone()
      const { position } = geometry.attributes
      for (let i = 0; i < position.count; i++) {
        sculpt(point.fromBufferAttribute(position, i).normalize())
        position.setXYZ(i, point.x, point.y, point.z)
      }
      geometry.computeVertexNormals()
      geometry.computeBoundingSphere()
      return geometry
    })
    const { center, radius } = levels[0].boundingSphere!
    // indirect: leave the triangle order alone, since this geometry is also drawn.
    const bvh = new MeshBVH(levels[SOLID_LEVEL], { indirect: true })
    return { levels, bvh, reach: center.length() + radius }
  })
}

/** Rock with grain, pits and colour variation at every scale, from the clouds' 3D noise. */
function createMaterial(noise: THREE.Texture, environment: THREE.Texture | null) {
  const material = new THREE.MeshStandardMaterial({
    roughness: 0.94,
    envMap: environment,
    envMapIntensity: 0.55,
    clippingPlanes: [cutaway],
  })
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uNoise = { value: noise }
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vRock;')
      .replace(
        '#include <begin_vertex>',
        '#include <begin_vertex>\nvRock = position * length(instanceMatrix[0].xyz);',
      )
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        /* glsl */ `#include <common>
        precision highp sampler3D;
        uniform sampler3D uNoise;
        varying vec3 vRock; // metres, turning with the rock

        // Height in metres. Each layer fades out before it gets too fine for the screen.
        float relief(vec3 p, float pixel) {
          float h = 0.0;
          if (pixel < 3.0) h += (textureLod(uNoise, p / 95.0, 0.0).g - 0.5) * 2.6 * (1.0 - smoothstep(1.0, 3.0, pixel));
          if (pixel < 0.8) h += (textureLod(uNoise, p.zxy / 27.0, 0.0).r - 0.5) * 1.5 * (1.0 - smoothstep(0.3, 0.8, pixel));
          if (pixel < 0.25) h += (textureLod(uNoise, p.yzx / 9.0, 0.0).g - 0.5) * 0.34 * (1.0 - smoothstep(0.08, 0.25, pixel));
          return h;
        }`,
      )
      .replace(
        '#include <color_fragment>',
        /* glsl */ `#include <color_fragment>
        vec3 rockX = dFdx(vRock), rockY = dFdy(vRock);
        float pixel = max(length(rockX), length(rockY));
        float height = relief(vRock, pixel);
        vec4 patches = textureLod(uNoise, vRock / 140.0 + 0.3, 0.0);
        diffuseColor.rgb *= mix(vec3(0.72, 0.74, 0.80), vec3(1.25, 1.02, 0.80), smoothstep(0.38, 0.62, patches.b));
        diffuseColor.rgb *= clamp(1.0 + height * 0.34, 0.4, 1.5); // dusty tops, dark pits`,
      )
      .replace(
        '#include <normal_fragment_maps>',
        /* glsl */ `#include <normal_fragment_maps>
        {
          vec2 slope = vec2(relief(vRock + rockX, pixel), relief(vRock + rockY, pixel)) - height;
          vec3 sx = dFdx(-vViewPosition), sy = dFdy(-vViewPosition);
          vec3 r1 = cross(sy, normal), r2 = cross(normal, sx);
          float det = dot(sx, r1) * faceDirection;
          normal = normalize(abs(det) * normal - sign(det) * (slope.x * r1 + slope.y * r2));
        }`,
      )
  }
  return material
}

function scatter(random: () => number, shapes: ReturnType<typeof createShapes>) {
  const rocks: Rock[] = []
  const along = new THREE.Vector3().subVectors(BELT_END, STATION_POSITION)
  const length = along.length()
  along.divideScalar(length)
  for (const [count, smallest, largest] of SIZES) {
    for (let placed = 0, tries = 0; placed < count && tries < count * 40; tries++) {
      const scale = smallest + (largest - smallest) * random() ** 2
      const shape = Math.floor(random() * SHAPES)
      const reach = shapes[shape].reach * scale
      const position = randomDirection(random)
      position.addScaledVector(along, -position.dot(along)).normalize()
      position.multiplyScalar((BELT_RADIUS - reach) * random() ** 0.6)
      position.addScaledVector(along, THREE.MathUtils.lerp(STATION_GAP + reach, length, random()))
      position.add(STATION_POSITION)
      const crowded = rocks.some((rock) => rock.position.distanceTo(position) < rock.reach + reach + 6)
      if (crowded) continue
      placed++
      rocks.push({
        bvh: shapes[shape].bvh,
        shape,
        distance: 0,
        position,
        rotation: new THREE.Quaternion().setFromAxisAngle(randomDirection(random), random() * 6.28),
        scale,
        reach,
        colour: new THREE.Color().setHSL(0.06 + random() * 0.04, 0.12 + random() * 0.16, 0.09 + random() * 0.09),
        axis: randomDirection(random),
        spin: ((0.4 + random()) * 0.5) / Math.sqrt(scale),
        loose: { velocity: new THREE.Vector3(), mass: scale ** 3 },
      })
    }
  }
  return rocks
}

export function createAsteroids(noise: THREE.Texture, environment: THREE.Texture | null) {
  const random = createRandom(7)
  const shapes = createShapes(random)
  const rocks = scatter(random, shapes)
  const material = createMaterial(noise, environment)
  const object = new THREE.Group()
  const meshes = shapes.map(({ levels }, shape) => {
    const capacity = rocks.filter((rock) => rock.shape === shape).length
    return levels.map((geometry, level) => {
      const mesh = new THREE.InstancedMesh(geometry, material, capacity)
      mesh.setColorAt(0, rocks[0].colour) // creates the colour buffer
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage)
      mesh.instanceColor!.setUsage(THREE.DynamicDrawUsage)
      mesh.frustumCulled = false // done per rock below
      mesh.renderOrder = level // near rocks first, to hide what is behind them
      object.add(mesh)
      return mesh
    })
  })

  const nearestFirst = [...rocks]
  const turn = new THREE.Quaternion()
  const matrix = new THREE.Matrix4()
  const size = new THREE.Vector3()
  const frustum = new THREE.Frustum()
  const bounds = new THREE.Sphere()

  return {
    object,
    solids: rocks as readonly Solid[],
    update(dt: number) {
      const keep = Math.exp(-DRAG * dt)
      for (const { rotation, axis, spin, position, loose } of rocks) {
        rotation.premultiply(turn.setFromAxisAngle(axis, spin * dt)).normalize()
        if (loose.velocity.lengthSq() < 1e-4) continue
        loose.velocity.clampLength(0, TOP_SPEED)
        position.addScaledVector(loose.velocity, dt)
        loose.velocity.multiplyScalar(keep)
      }
    },
    /** Pick what to draw, and how finely, for this frame's view. */
    show(camera: THREE.PerspectiveCamera) {
      for (const levels of meshes) for (const mesh of levels) mesh.count = 0
      matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
      frustum.setFromProjectionMatrix(matrix)
      const zoom = camera.projectionMatrix.elements[5] / 2
      for (const rock of rocks) {
        rock.distance = Math.max(rock.position.distanceTo(camera.position) - rock.reach, 1)
      }
      nearestFirst.sort((a, b) => a.distance - b.distance)
      for (const rock of nearestFirst) {
        bounds.set(rock.position, rock.reach)
        if (!frustum.intersectsSphere(bounds)) continue
        const onScreen = (rock.scale * zoom) / rock.distance
        const mesh = meshes[rock.shape][LEVELS.findIndex(({ above }) => onScreen >= above)]
        matrix.compose(rock.position, rock.rotation, size.setScalar(rock.scale))
        mesh.setMatrixAt(mesh.count, matrix)
        mesh.setColorAt(mesh.count, rock.colour)
        mesh.count++
      }
      for (const levels of meshes) {
        for (const mesh of levels) {
          mesh.visible = mesh.count > 0
          mesh.instanceMatrix.needsUpdate = mesh.visible
          mesh.instanceColor!.needsUpdate = mesh.visible
        }
      }
    },
  }
}
