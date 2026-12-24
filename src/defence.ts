import type { Cargo } from './cargo.ts'

export const SHIELD = 100
export const HULL = 100
const RECHARGE_DELAY = 5 // seconds without a hit
const RECHARGE = 18 // per second
const REPAIR_PRICE = 3 // credits per point of hull
const STORAGE_KEY = 'hull'

/** The ship's shield, which recharges, and the hull under it, which only the dock can repair. */
export function createDefence() {
  const saved = Number(localStorage.getItem(STORAGE_KEY) ?? HULL)
  let hull = saved > 0 && saved <= HULL ? saved : HULL
  let shield = SHIELD
  let sinceHit = Infinity
  const save = () => localStorage.setItem(STORAGE_KEY, String(hull))

  return {
    get shield() {
      return shield
    },
    get hull() {
      return hull
    },
    get destroyed() {
      return hull <= 0
    },
    get sinceHit() {
      return sinceHit
    },
    /** Take damage. Returns what stopped it. */
    hit(damage: number): 'shield' | 'hull' {
      sinceHit = 0
      const absorbed = Math.min(shield, damage)
      shield -= absorbed
      if (absorbed === damage) return 'shield'
      hull = Math.max(0, hull - (damage - absorbed))
      if (hull > 0) save()
      return 'hull'
    },
    update(dt: number) {
      sinceHit += dt
      if (sinceHit > RECHARGE_DELAY) shield = Math.min(SHIELD, shield + RECHARGE * dt)
    },
    get repairPrice() {
      return Math.ceil((HULL - hull) * REPAIR_PRICE)
    },
    /** Repair as much as the pilot can pay for. Returns whether anything was done. */
    repair(cargo: Cargo) {
      const price = Math.min(this.repairPrice, cargo.credits)
      if (price <= 0) return false
      hull = price === this.repairPrice ? HULL : hull + price / REPAIR_PRICE
      cargo.pay(price)
      save()
      return true
    },
    /** A new ship. */
    restore() {
      hull = HULL
      shield = SHIELD
      sinceHit = Infinity
      save()
    },
  }
}
export type Defence = ReturnType<typeof createDefence>
