import { type Ore, ORE_KINDS } from './cargo.ts'

// Everything is synthesised, so there are no sound files to load.

const VOLUME = 0.7
const STORAGE_KEY = 'muted'

/** What the continuous sounds follow, once per frame. */
export interface SoundState {
  power: number // main engine, 0 to 1.6
  speed: number // metres per second
  thrusters: number // sideways and braking thrust, 0 to 1
  beam: 'off' | 'missing' | 'cutting'
  damage: number // of the rock being cut, 0 to 1
  lock: number // on to a raider, 0 to 1
}

type Playable = AudioBufferSourceNode | OscillatorNode

function noiseBuffer(context: BaseAudioContext, brown: boolean) {
  const buffer = context.createBuffer(1, context.sampleRate * 4, context.sampleRate)
  const data = buffer.getChannelData(0)
  let level = 0
  for (let i = 0; i < data.length; i++) {
    const white = Math.random() * 2 - 1
    level = brown ? (level + white * 0.02) / 1.02 : white
    data[i] = brown ? level * 3.5 : white * 0.5
  }
  // Blend the end into the start so the loop has no click.
  const fade = 2000
  for (let i = 0; i < fade; i++) {
    const at = data.length - fade + i
    data[at] = data[at] * (1 - i / fade) + data[0] * (i / fade)
  }
  return buffer
}

/** The sounds themselves, on any audio context. */
export function buildSounds(context: BaseAudioContext, output: AudioNode) {
  const rumble = noiseBuffer(context, true)
  const hiss = noiseBuffer(context, false)

  function filter(type: BiquadFilterType, frequency: number, q = 0.7) {
    const node = context.createBiquadFilter()
    node.type = type
    node.frequency.value = frequency
    node.Q.value = q
    return node
  }
  function gain(value: number) {
    const node = context.createGain()
    node.gain.value = value
    return node
  }
  function noise(buffer: AudioBuffer, loop = true) {
    const node = context.createBufferSource()
    node.buffer = buffer
    node.loop = loop
    return node
  }
  function oscillator(type: OscillatorType, frequency: number) {
    const node = context.createOscillator()
    node.type = type
    node.frequency.value = frequency
    return node
  }
  function chain(...nodes: AudioNode[]) {
    nodes.reduce((from, to) => from.connect(to))
    nodes[nodes.length - 1].connect(output)
  }

  // --- continuous layers, silent until `update` turns them up
  const engineTone = filter('lowpass', 90)
  const engineLevel = gain(0)
  const engineNoise = noise(rumble)
  const engineHum = [oscillator('sawtooth', 41), oscillator('sawtooth', 41.7)]
  const humLevel = gain(0.22)
  chain(engineNoise, engineTone, engineLevel)
  for (const hum of engineHum) hum.connect(humLevel)
  humLevel.connect(engineTone)

  const roarLevel = gain(0) // the harsh edge of full power and boost
  const roar = noise(hiss)
  const roarTone = filter('bandpass', 500, 0.5)
  chain(roar, roarTone, roarLevel)

  const thrusterLevel = gain(0)
  const thruster = noise(hiss)
  chain(thruster, filter('highpass', 1400), filter('lowpass', 5200), thrusterLevel)

  const beamLevel = gain(0)
  const beamTone = filter('lowpass', 1500, 3)
  const beamHum = [oscillator('sawtooth', 98), oscillator('sawtooth', 147.6), oscillator('square', 49)]
  for (const hum of beamHum) hum.connect(beamTone)
  chain(beamTone, beamLevel)
  const sizzleLevel = gain(0)
  const sizzle = noise(hiss)
  const sizzleTone = filter('bandpass', 2600, 1.2)
  chain(sizzle, sizzleTone, sizzleLevel)

  // A slow, quiet chord, so that empty space is not dead silent.
  const padTone = filter('lowpass', 420)
  const padLevel = gain(0.035)
  const pad = [55, 82.6, 110.3, 164.4, 207.2].map((frequency) => oscillator('triangle', frequency))
  for (const note of pad) note.connect(padTone)
  const swell = oscillator('sine', 0.05)
  const swellDepth = gain(170)
  swell.connect(swellDepth).connect(padTone.frequency)
  chain(padTone, padLevel)

  const layers: Playable[] = [
    engineNoise, ...engineHum, roar, thruster, ...beamHum, sizzle, ...pad, swell,
  ]
  layers.forEach((layer) => layer.start())

  const ease = (param: AudioParam, value: number, seconds = 0.08) =>
    param.setTargetAtTime(value, context.currentTime, seconds)

  // --- one-off sounds
  /** A sound that starts at once and dies away. */
  function strike(source: Playable, level: number, seconds: number, tone?: BiquadFilterNode, delay = 0) {
    const start = context.currentTime + delay
    const envelope = gain(0)
    envelope.gain.setValueAtTime(0, start)
    envelope.gain.linearRampToValueAtTime(level, start + 0.006)
    envelope.gain.exponentialRampToValueAtTime(0.0001, start + seconds)
    if (tone) chain(source, tone, envelope)
    else chain(source, envelope)
    source.start(start)
    source.stop(start + seconds)
    source.onended = () => envelope.disconnect()
  }
  function drop(from: number, to: number, seconds: number, type: OscillatorType = 'sine') {
    const node = oscillator(type, from)
    node.frequency.setValueAtTime(from, context.currentTime)
    node.frequency.exponentialRampToValueAtTime(to, context.currentTime + seconds)
    return node
  }
  const note = (frequency: number, level: number, seconds: number, delay = 0) => {
    strike(oscillator('triangle', frequency), level, seconds, undefined, delay)
    strike(oscillator('sine', frequency * 2), level * 0.35, seconds * 0.6, undefined, delay)
  }

  let lastPickup = -1
  let nextBeep = 0
  let run = 0 // pickups in quick succession climb in pitch

  return {
    update({ power, speed, thrusters, beam, damage, lock }: SoundState) {
      const push = Math.min(power, 1.6)
      ease(engineLevel.gain, 0.16 + push * 0.42)
      ease(engineTone.frequency, 85 + push * 330 + Math.min(speed, 700) * 0.25)
      engineHum.forEach((hum, i) => ease(hum.frequency, (41 + i * 0.7) * (1 + push * 0.55), 0.2))
      ease(roarLevel.gain, 0.17 * Math.max(push - 0.35, 0) ** 1.5)
      ease(roarTone.frequency, 350 + push * 500)
      ease(thrusterLevel.gain, Math.min(thrusters, 1) * 0.1, 0.05)
      ease(beamLevel.gain, beam === 'off' ? 0 : 0.085, 0.03)
      ease(beamTone.frequency, beam === 'cutting' ? 900 + damage * 1800 : 600)
      ease(sizzleLevel.gain, beam === 'cutting' ? 0.12 + damage * 0.16 : 0, 0.04)
      // Beeps come faster and higher until the lock is complete.
      if (lock > 0 && context.currentTime > nextBeep) {
        nextBeep = context.currentTime + (lock === 1 ? 0.12 : 0.34 - lock * 0.2)
        strike(oscillator('square', 620 + lock * 500), lock === 1 ? 0.1 : 0.08, 0.09, filter('lowpass', 2200))
      }
    },
    /** A rock breaking. `size` is its radius in metres. */
    crack(size: number, distance: number) {
      const near = 1 / (1 + (distance / 150) ** 2)
      const big = Math.min(size / 40, 1)
      const seconds = 0.5 + big * 1.8
      const tone = filter('lowpass', 5000 - big * 2000)
      tone.frequency.exponentialRampToValueAtTime(200, context.currentTime + seconds)
      strike(noise(hiss, false), (0.9 + big * 0.6) * near, seconds, tone)
      // Pieces breaking off, which small speakers can play better than the boom.
      for (let i = 0; i < 6; i++) {
        const snap = filter('bandpass', 500 + Math.random() * 1600, 1.5)
        strike(noise(hiss, false), (0.5 + Math.random() * 0.6) * near, 0.07 + Math.random() * 0.12, snap, Math.random() * seconds * 0.4)
      }
      strike(drop(130 - big * 50, 28, seconds), (0.35 + big * 0.5) * near, seconds)
    },
    /** The ship hitting something, at `speed` metres per second. */
    impact(speed: number) {
      const hard = Math.min(speed / 150, 1)
      strike(drop(95, 32, 0.5), 0.3 + hard * 0.6, 0.35 + hard * 0.4)
      strike(noise(rumble, false), 0.4 + hard * 0.6, 0.25 + hard * 0.5, filter('lowpass', 1000 + hard * 1500))
      if (hard > 0.15) strike(oscillator('square', 187), 0.05 * hard, 0.7, filter('bandpass', 900, 6))
    },
    collect(ore: Ore) {
      const now = context.currentTime
      if (now - lastPickup < 0.045) return
      run = now - lastPickup < 0.8 ? Math.min(run + 1, 7) : 0
      lastPickup = now
      const scale = [0, 2, 4, 7, 9, 12, 14, 16]
      note(440 * 2 ** ((scale[run] + ORE_KINDS.indexOf(ore) * 5) / 12), 0.13, 0.28)
    },
    alarm() {
      for (let i = 0; i < 6; i++) {
        strike(oscillator('sawtooth', i % 2 ? 440 : 587), 0.34, 0.3, filter('lowpass', 1800), i * 0.24)
      }
    },
    /** A raider's gun. */
    shot(distance: number) {
      const near = 1 / (1 + (distance / 160) ** 2)
      strike(drop(900, 180, 0.13, 'sawtooth'), 0.4 * near, 0.14, filter('lowpass', 3000))
    },
    launched() {
      const tone = filter('bandpass', 500, 0.8)
      tone.frequency.exponentialRampToValueAtTime(2600, context.currentTime + 0.5)
      strike(noise(hiss, false), 0.7, 0.9, tone)
      strike(drop(150, 50, 0.3), 0.4, 0.35)
    },
    exploded(distance: number, big: boolean) {
      const near = 1 / (1 + (distance / 350) ** 2)
      const seconds = big ? 2.2 : 0.9
      const tone = filter('lowpass', big ? 3200 : 4200)
      tone.frequency.exponentialRampToValueAtTime(120, context.currentTime + seconds)
      strike(noise(hiss, false), (big ? 1.5 : 0.8) * near, seconds, tone)
      strike(drop(110, 26, seconds), (big ? 0.9 : 0.4) * near, seconds)
    },
    hurt(stoppedBy: 'shield' | 'hull') {
      if (stoppedBy === 'shield') {
        strike(drop(1300, 420, 0.22, 'triangle'), 0.55, 0.3)
        strike(noise(hiss, false), 0.3, 0.15, filter('highpass', 2500))
      } else {
        strike(noise(rumble, false), 1.6, 0.35, filter('lowpass', 1800))
        strike(drop(140, 45, 0.3), 0.5, 0.35)
        strike(oscillator('square', 210), 0.09, 0.25, filter('bandpass', 1100, 5))
      }
    },
    docked() {
      strike(drop(80, 35, 0.6), 0.8, 0.7)
      strike(noise(rumble, false), 0.7, 0.4, filter('lowpass', 900))
      strike(oscillator('square', 142), 0.07, 0.9, filter('bandpass', 700, 8))
      strike(noise(hiss, false), 0.12, 1.6, filter('highpass', 2500), 0.35)
    },
    undocked() {
      strike(noise(hiss, false), 0.25, 1.3, filter('highpass', 1800))
      strike(drop(60, 38, 0.4), 0.6, 0.5)
    },
    sold() {
      ;[523.3, 659.3, 784, 1046.5].forEach((frequency, i) => note(frequency, 0.16, 0.5, i * 0.075))
    },
    bought() {
      ;[392, 587.3, 784].forEach((frequency, i) => note(frequency, 0.18, 0.7, i * 0.12))
      strike(noise(hiss, false), 0.1, 0.5, filter('bandpass', 1800, 3))
    },
    refused() {
      strike(oscillator('square', 147), 0.09, 0.16, filter('lowpass', 900))
      strike(oscillator('square', 110), 0.09, 0.24, filter('lowpass', 900), 0.13)
    },
  }
}

type Sounds = ReturnType<typeof buildSounds>

/** Everything goes through here on its way to the speakers: evens out loud moments. */
export function buildOutput(context: BaseAudioContext, volume: number) {
  const input = new DynamicsCompressorNode(context, { threshold: -10, ratio: 12, attack: 0.002 })
  const level = new GainNode(context, { gain: volume })
  // Rounds off peaks too quick for the compressor.
  const curve = Float32Array.from({ length: 1025 }, (_, i) => {
    const x = Math.abs(i / 512 - 1)
    return Math.sign(i - 512) * (x < 0.6 ? x : 0.6 + 0.35 * Math.tanh((x - 0.6) / 0.35))
  })
  input.connect(level).connect(new WaveShaperNode(context, { curve })).connect(context.destination)
  return { input, level }
}

/** Plays the game's sound. Browsers only allow it to start after a click or key press. */
export function createSound() {
  let context: AudioContext | undefined
  let sounds: Sounds | undefined
  let master: GainNode | undefined
  let muted = localStorage.getItem(STORAGE_KEY) === 'yes'

  function start() {
    if (!context) {
      context = new AudioContext()
      const output = buildOutput(context, muted ? 0 : VOLUME)
      master = output.level
      sounds = buildSounds(context, output.input)
    }
    if (context.state === 'suspended' && !document.hidden) void context.resume()
  }
  window.addEventListener('pointerdown', start)
  window.addEventListener('keydown', start)
  // The game stops drawing while its tab is hidden, so stop the engine noise too.
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) void context?.suspend()
    else void context?.resume()
  })

  return {
    /** Play something, if sound has started. */
    play(what: (sounds: Sounds) => void) {
      if (sounds && context?.state === 'running') what(sounds)
    },
    toggleMute() {
      muted = !muted
      localStorage.setItem(STORAGE_KEY, muted ? 'yes' : 'no')
      if (master && context) master.gain.setTargetAtTime(muted ? 0 : VOLUME, context.currentTime, 0.03)
    },
  }
}
