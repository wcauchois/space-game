export const ORES = {
  iron: { name: 'Iron', price: 8, share: 0.7, colour: 0xa9c4dc },
  copper: { name: 'Copper', price: 22, share: 0.22, colour: 0xff7a3c },
  gold: { name: 'Gold', price: 85, share: 0.08, colour: 0xffcc33 },
}
export type Ore = keyof typeof ORES
export const ORE_KINDS = Object.keys(ORES) as Ore[]

/** What the dock sells. `values` starts with what the ship comes with. */
export const UPGRADES = {
  hold: { name: 'Cargo hold', values: [60, 90, 130, 180], show: (tonnes: number) => `${tonnes} t` },
  beam: { name: 'Mining beam', values: [1, 1.5, 2.2, 3.2], show: (factor: number) => `${factor}× power` },
  engine: { name: 'Engines', values: [1, 1.2, 1.45, 1.75], show: (factor: number) => `${factor}× thrust` },
  pull: { name: 'Ore collector', values: [160, 240, 340, 460], show: (metres: number) => `${metres} m` },
}
export type Upgrade = keyof typeof UPGRADES
export const UPGRADE_KINDS = Object.keys(UPGRADES) as Upgrade[]
const PRICES = [600, 1800, 5000] // for each level in turn

const STORAGE_KEY = 'progress'

/** The ship's hold, its upgrades and the pilot's money. They survive a reload. */
export function createCargo() {
  const tonnes: Record<Ore, number> = { iron: 0, copper: 0, gold: 0 }
  const levels: Record<Upgrade, number> = { hold: 0, beam: 0, engine: 0, pull: 0 }
  let credits = 0

  const whole = (value: unknown) => (Number.isFinite(value) ? Math.max(0, Math.floor(value as number)) : 0)
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    credits = whole(saved.credits)
    for (const ore of ORE_KINDS) tonnes[ore] = whole(saved.tonnes?.[ore])
    for (const kind of UPGRADE_KINDS) levels[kind] = Math.min(whole(saved.levels?.[kind]), PRICES.length)
  } catch {
    // Unreadable save: start afresh.
  }
  const save = () => localStorage.setItem(STORAGE_KEY, JSON.stringify({ credits, tonnes, levels }))
  const sum = (each: (ore: Ore) => number) => ORE_KINDS.reduce((total, ore) => total + each(ore), 0)

  /** What an upgrade is worth right now. */
  const strength = (kind: Upgrade) => UPGRADES[kind].values[levels[kind]]

  return {
    strength,
    levels: levels as Readonly<Record<Upgrade, number>>,
    tonnes: tonnes as Readonly<Record<Ore, number>>,
    get credits() {
      return credits
    },
    get used() {
      return sum((ore) => tonnes[ore])
    },
    get value() {
      return sum((ore) => tonnes[ore] * ORES[ore].price)
    },
    get capacity() {
      return strength('hold')
    },
    get full() {
      return this.used >= this.capacity
    },
    /** Price of the next level, or null if there is none. */
    price: (kind: Upgrade): number | null => PRICES[levels[kind]] ?? null,
    /** Returns whether it was bought. */
    buy(kind: Upgrade) {
      const price = this.price(kind)
      if (price === null || price > credits) return false
      credits -= price
      levels[kind]++
      save()
      return true
    },
    add(ore: Ore) {
      tonnes[ore]++
      save()
    },
    earn(amount: number) {
      credits += amount
      save()
    },
    pay(amount: number) {
      credits = Math.max(0, credits - amount)
      save()
    },
    /** Lose everything in the hold. */
    lose() {
      for (const ore of ORE_KINDS) tonnes[ore] = 0
      save()
    },
    /** Returns the credits earned. */
    sellAll() {
      const earned = this.value
      credits += earned
      for (const ore of ORE_KINDS) tonnes[ore] = 0
      save()
      return earned
    },
  }
}
export type Cargo = ReturnType<typeof createCargo>
