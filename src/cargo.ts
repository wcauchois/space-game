export const ORES = {
  iron: { name: 'Iron', price: 8, share: 0.7, colour: 0xa9c4dc },
  copper: { name: 'Copper', price: 22, share: 0.22, colour: 0xff7a3c },
  gold: { name: 'Gold', price: 85, share: 0.08, colour: 0xffcc33 },
}
export type Ore = keyof typeof ORES
export const ORE_KINDS = Object.keys(ORES) as Ore[]
export const CAPACITY = 60 // tonnes

const STORAGE_KEY = 'progress'

/** The ship's hold and the pilot's money. Both survive a reload. */
export function createCargo() {
  const tonnes: Record<Ore, number> = { iron: 0, copper: 0, gold: 0 }
  let credits = 0

  const whole = (value: unknown) => (Number.isFinite(value) ? Math.max(0, Math.floor(value as number)) : 0)
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    credits = whole(saved.credits)
    for (const ore of ORE_KINDS) tonnes[ore] = whole(saved.tonnes?.[ore])
  } catch {
    // Unreadable save: start afresh.
  }
  const save = () => localStorage.setItem(STORAGE_KEY, JSON.stringify({ credits, tonnes }))
  const sum = (each: (ore: Ore) => number) => ORE_KINDS.reduce((total, ore) => total + each(ore), 0)

  return {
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
    get full() {
      return this.used >= CAPACITY
    },
    add(ore: Ore) {
      tonnes[ore]++
      save()
    },
    sellAll() {
      credits += this.value
      for (const ore of ORE_KINDS) tonnes[ore] = 0
      save()
    },
  }
}
export type Cargo = ReturnType<typeof createCargo>
