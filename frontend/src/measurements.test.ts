import { expect, it } from 'vitest'
import type { Measurement } from './api'
import { group, latestOnly } from './measurements'

const row = (change: Partial<Measurement>) =>
  ({ response: '強度', age_days: 28, unit: 'MPa', run_order: 1, batch: 'B1', specimen: 'S1', version: 1, ...change }) as Measurement

it('separates properties and ages', () => {
  const sets = group([row({}), row({ age_days: 7 }), row({ response: '坍度' }), row({ run_order: 2 })])
  expect(sets.map((set) => [set.response, set.age_days, set.rows.length])).toEqual([
    ['強度', 28, 2],
    ['強度', 7, 1],
    ['坍度', 28, 1],
  ])
})

it('keeps only the newest version of each specimen', () => {
  const rows = [row({ value: 40 }), row({ value: 45, version: 2 }), row({ specimen: 'S2', value: 41 })]
  const [set] = group(rows)
  expect(set.rows.filter(latestOnly(set)).map((item) => item.value)).toEqual([45, 41])
})
