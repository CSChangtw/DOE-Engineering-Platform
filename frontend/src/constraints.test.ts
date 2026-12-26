import { expect, it } from 'vitest'
import { constraintLabel } from './constraints'

it('describes a limit like the server does', () => {
  expect(constraintLabel({ terms: { a: 1, b: 1 }, low: null, high: 60 })).toBe('a + b ≤ 60')
  expect(constraintLabel({ terms: { a: 1, b: -2 }, low: null, high: 0 })).toBe('a − 2 × b ≤ 0')
  expect(constraintLabel({ terms: { a: -1, b: 0.5 }, low: 0.1, high: null })).toBe('−a + 0.5 × b ≥ 0.1')
  expect(constraintLabel({ terms: { a: 1, b: 1 }, low: 20, high: 60 })).toBe('20 ≤ a + b ≤ 60')
})
