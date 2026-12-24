import { type PerspectiveCamera, Vector3 } from 'three'
import { type Cargo, ORE_KINDS, ORES, UPGRADE_KINDS, UPGRADES } from './cargo.ts'
import type { Combat } from './combat.ts'
import { type Defence, HULL, SHIELD } from './defence.ts'
import type { Flight } from './flight.ts'
import type { Miner } from './miners.ts'
import type { Target } from './mining.ts'
import { LOCK_CONE, RACK } from './missiles.ts'

const STICK_RADIUS = 90 // pixels on screen at full deflection

const MINER_RANGE = 1000 // metres within which the friendly miners are marked
const MINER_DOING = {
  prospecting: 'Looking for ore',
  mining: 'Mining',
  hauling: 'Hauling ore',
  unloading: 'Unloading',
}

const markup = `
  <div class="target"><i></i><span></span></div>
  <div class="rock"><span></span><div class="bar"><i></i></div></div>
  <div class="miners"></div>
  <div class="raiders"></div>
  <div class="lock"></div>
  <div class="nose"></div>
  <div class="drift"></div>
  <div class="ring"></div>
  <div class="stick"></div>
  <div class="prompt"></div>
  <div class="hurt"></div>
  <div class="defence">
    <div class="shield">Shield <div class="bar"><i></i></div></div>
    <div class="hull">Hull <div class="bar"><i></i></div></div>
    <div class="missiles">Missiles <span></span></div>
  </div>
  <div class="readout">
    <div><b class="speed">0</b> m/s</div>
    <div class="bar"><i></i></div>
    <div>Limit <span class="limit"></span></div>
    <div class="mode"></div>
    <div>Cargo <span class="cargo"></span></div>
    <div>Credits <span class="credits"></span></div>
  </div>
  <div class="trade"></div>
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
      <dt>Hold click</dt><dd>Mine</dd>
      <dt>Right click</dt><dd>Fire a missile once locked on</dd>
      <dt>F</dt><dd>Dock / undock</dd>
      <dt>R</dt><dd>Sell cargo when docked</dd>
      <dt>T</dt><dd>Repair hull when docked</dd>
      <dt>1 to 4</dt><dd>Buy upgrades when docked</dd>
      <dt>Wheel</dt><dd>Speed limit</dd>
      <dt>Z + mouse</dt><dd>Look around</dd>
      <dt>Z + wheel</dt><dd>Camera distance</dd>
      <dt>M</dt><dd>Sound on / off</dd>
      <dt>Esc</dt><dd>Release mouse</dd>
    </dl>
  </div>
`

function miningPrompt(target: Target | null, cargo: Cargo) {
  if (!target) return ''
  if (cargo.full) return 'Cargo full. Sell it at the dock'
  return cargo.used === 0 && target.rock.damage === 0 ? 'Hold the mouse button to mine' : ''
}

const money = (credits: number) => credits.toLocaleString('en')

function dockPanel(cargo: Cargo, defence: Defence) {
  const ores = ORE_KINDS.filter((ore) => cargo.tonnes[ore] > 0).map((ore) => {
    const { name, price } = ORES[ore]
    const tonnes = cargo.tonnes[ore]
    return `<tr><td>${name}</td><td>${tonnes} t</td><td>× ${price}</td><td>${money(tonnes * price)}</td></tr>`
  })
  const trade = ores.length
    ? `<table>${ores.join('')}</table><div class="total">Press R to sell for ${money(cargo.value)} credits</div>`
    : 'No cargo to sell. Mine some rocks in the belt.'

  const upgrades = UPGRADE_KINDS.map((kind, i) => {
    const { name, values, show } = UPGRADES[kind]
    const level = cargo.levels[kind]
    const price = cargo.price(kind)
    const change = price === null ? show(values[level]) : `${show(values[level])} → ${show(values[level + 1])}`
    const affordable = price !== null && price <= cargo.credits
    return `<tr class="${affordable ? 'affordable' : ''}"><td><kbd>${i + 1}</kbd> ${name}</td><td>${change}</td>
      <td>${price === null ? 'Best' : money(price)}</td></tr>`
  })
  const price = defence.repairPrice
  const repair =
    price > 0
      ? `<h1>Hull at ${Math.ceil(defence.hull)}%</h1>
        <div class="total">${cargo.credits > 0 ? `Press T to repair for ${money(Math.min(price, cargo.credits))} credits` : 'Repairs cost credits. Sell some cargo first'}</div>`
      : ''
  return `<h1>Trade</h1>${trade}${repair}
    <h1>Upgrades</h1><table>${upgrades.join('')}</table>
    <div class="total">Press 1 to ${UPGRADE_KINDS.length} to buy. You have ${money(cargo.credits)} credits</div>`
}

export function createHud(parent: HTMLElement) {
  const root = document.createElement('div')
  root.className = 'hud'
  root.innerHTML = markup
  parent.append(root)
  const find = (selector: string) => root.querySelector<HTMLElement>(selector)!
  const target = find('.target')
  const prompt = find('.prompt')
  const targetLabel = find('.target span')
  const nose = find('.nose')
  const drift = find('.drift')
  const stickDot = find('.stick')
  const speed = find('.speed')
  const rock = find('.rock')
  const rockLabel = find('.rock span')
  const rockBar = find('.rock i')
  const hold = find('.cargo')
  const credits = find('.credits')
  const trade = find('.trade')
  const bar = find('.readout .bar i')
  const limit = find('.limit')
  const mode = find('.mode')
  const lockRing = find('.lock')
  const hurt = find('.hurt')
  const defencePanel = find('.defence')
  const shieldBar = find('.shield i')
  const hullBar = find('.hull i')
  const missileRack = find('.missiles span')
  const raiderMarks: HTMLElement[] = []
  const minerMarks: HTMLElement[] = []
  const point = new Vector3()

  function place(element: HTMLElement, at: Vector3) {
    const x = (at.x * 0.5 + 0.5) * parent.clientWidth
    const y = (-at.y * 0.5 + 0.5) * parent.clientHeight
    element.style.transform = `translate(${x}px, ${y}px)`
  }

  // Place a marker on something far away in the given world direction.
  function mark(element: HTMLElement, direction: Vector3, camera: PerspectiveCamera) {
    point.copy(direction).multiplyScalar(1000).add(camera.position).project(camera)
    element.hidden = point.z > 1
    place(element, point)
  }

  // Mark a place, or if it is out of view, the edge of the screen on the way to it.
  function pointOut(element: HTMLElement, goal: Vector3, camera: PerspectiveCamera) {
    point.copy(goal).applyMatrix4(camera.matrixWorldInverse)
    const behind = point.z > 0
    if (behind) point.z = -point.z
    point.applyMatrix4(camera.projectionMatrix)
    const scale = Math.max(Math.abs(point.x) / 0.92, Math.abs(point.y) / 0.88)
    const outside = behind || scale > 1
    if (outside && scale > 0) point.divideScalar(scale)
    place(element, point)
    element.classList.toggle('outside', outside)
  }

  // Only on screen: they are company, not something to look out for.
  function showMiners(flight: Flight, camera: PerspectiveCamera, miners: readonly Miner[]) {
    miners.forEach(({ name, state, position }, i) => {
      if (!minerMarks[i]) {
        minerMarks[i] = document.createElement('div')
        minerMarks[i].className = 'miner'
        minerMarks[i].innerHTML = `<span><b>${name}</b><br><i></i></span>`
        find('.miners').append(minerMarks[i])
      }
      const mark = minerMarks[i]
      const metres = position.distanceTo(flight.position)
      point.copy(position).project(camera)
      mark.hidden = metres > MINER_RANGE || point.z > 1
      if (mark.hidden) return
      place(mark, point)
      mark.querySelector('i')!.textContent = MINER_DOING[state]
    })
  }

  function showCombat(flight: Flight, camera: PerspectiveCamera, combat: Combat, defence: Defence) {
    const { raiders, missiles } = combat
    while (raiderMarks.length < raiders.length) {
      const mark = document.createElement('div')
      mark.className = 'raider'
      mark.innerHTML = '<i></i><span></span>'
      find('.raiders').append(mark)
      raiderMarks.push(mark)
    }
    raiderMarks.forEach((mark, i) => {
      const raider = raiders[i]
      mark.hidden = !raider
      if (!raider) return
      pointOut(mark, raider.position, camera)
      mark.lastElementChild!.textContent = `${raider.position.distanceTo(flight.position).toFixed(0)} m`
      const progress = raider === missiles.target ? missiles.progress : 0
      mark.style.setProperty('--lock', String(progress))
      mark.classList.toggle('locked', progress === 1)
    })
    lockRing.hidden = raiders.length === 0
    if (!lockRing.hidden) {
      mark(lockRing, direction.set(0, 0, 1).applyQuaternion(flight.rotation), camera)
      const radius = (Math.tan(LOCK_CONE) * camera.projectionMatrix.elements[5] * parent.clientHeight) / 2
      lockRing.style.setProperty('--radius', `${radius}px`)
    }

    shieldBar.style.width = `${(defence.shield / SHIELD) * 100}%`
    hullBar.style.width = `${(defence.hull / HULL) * 100}%`
    defencePanel.classList.toggle('weak', defence.hull < HULL * 0.35)
    missileRack.textContent = '▮'.repeat(missiles.rack) + '▯'.repeat(RACK - missiles.rack)
    hurt.style.opacity = String(Math.max(0, 1 - defence.sinceHit * 3))
    hurt.classList.toggle('bare', defence.shield === 0)
  }

  let shownTrade = ''
  const direction = new Vector3()
  return {
    update(
      flight: Flight,
      camera: PerspectiveCamera,
      docking: { port: Vector3; docked: boolean; prompt(flight: Flight): string },
      mining: { target: Target | null },
      cargo: Cargo,
      combat: Combat,
      defence: Defence,
      miners: readonly Miner[],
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

      target.hidden = docking.docked
      pointOut(target, docking.port, camera)
      const away = flight.position.distanceTo(docking.port)
      targetLabel.textContent = away < 1000 ? `Dock ${away.toFixed(0)} m` : `Dock ${(away / 1000).toFixed(1)} km`
      showMiners(flight, camera, miners)
      showCombat(flight, camera, combat, defence)

      const { target: locked, progress, rack } = combat.missiles
      const fire = !locked || progress < 1 ? '' : rack > 0 ? 'Locked on. Right-click to fire' : 'No missiles ready'
      const urgent = defence.destroyed ? 'Ship destroyed. Your cargo is lost' : combat.notice || fire
      prompt.textContent = urgent || docking.prompt(flight) || miningPrompt(mining.target, cargo)
      prompt.classList.toggle('urgent', urgent !== '')

      rock.hidden = !mining.target
      if (mining.target) {
        const { rock: aimed, distance } = mining.target
        place(rock, point.copy(aimed.position).project(camera))
        rockLabel.textContent = `${ORES[aimed.ore].name} ${distance.toFixed(0)} m`
        rockBar.style.width = `${aimed.damage * 100}%`
      }
      hold.textContent = `${cargo.used} / ${cargo.capacity} t`
      credits.textContent = money(cargo.credits)
      trade.hidden = !docking.docked
      const state = `${docking.docked} ${cargo.credits} ${cargo.used} ${defence.hull}`
      if (state !== shownTrade) {
        shownTrade = state
        trade.innerHTML = dockPanel(cargo, defence)
      }
      mark(nose, direction.set(0, 0, 1).applyQuaternion(flight.rotation), camera)
      if (metres > 2) mark(drift, direction.copy(flight.velocity).normalize(), camera)
      else drift.hidden = true
      stickDot.style.transform = `translate(${stick.x * STICK_RADIUS}px, ${-stick.y * STICK_RADIUS}px)`
    },
  }
}
