import type { ConstraintSpec } from './api'
import { num } from './format'

/** The same wording as the server, e.g. "20 ≤ 爐石粉 + 2 × 飛灰 ≤ 60". */
export function constraintLabel({ terms, low, high }: ConstraintSpec): string {
  let text = ''
  for (const [name, factor] of Object.entries(terms)) {
    const size = Math.abs(factor) === 1 ? '' : `${num(Math.abs(factor), 6)} × `
    text += `${text ? (factor < 0 ? ' − ' : ' + ') : factor < 0 ? '−' : ''}${size}${name}`
  }
  if (low != null && high != null) return `${num(low, 6)} ≤ ${text} ≤ ${num(high, 6)}`
  return high != null ? `${text} ≤ ${num(high, 6)}` : `${text} ≥ ${num(low, 6)}`
}
