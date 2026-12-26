import { describe, expect, it } from 'vitest'
import { buildOptions, DEFAULTS, formFrom } from './designOptions'

describe('design options', () => {
  it('sends only the options the method knows', () => {
    const common = { replicates: 1, randomize: true }
    expect(buildOptions('D01', DEFAULTS, 3)).toEqual(common)
    expect(buildOptions('D02', DEFAULTS, 5)).toEqual({ ...common, center_points: 0 })
    expect(buildOptions('D09', DEFAULTS, 3)).toEqual({ ...common, center_points: 3 })
    expect(buildOptions('D07', DEFAULTS, 3)).toEqual({ ...common, construction: 'auto' })
    expect(buildOptions('D10', DEFAULTS, 3)).not.toHaveProperty('fraction')
    expect(buildOptions('D10', DEFAULTS, 5)).toHaveProperty('fraction', 0)
    expect(buildOptions('D08', DEFAULTS, 3)).not.toHaveProperty('design')
  })

  it('leaves out a seed that is not used', () => {
    const form = { ...DEFAULTS, seed: '42' }
    expect(buildOptions('D01', form, 2)).toHaveProperty('random_seed', 42)
    expect(buildOptions('D01', { ...form, randomize: false }, 2)).not.toHaveProperty('random_seed')
  })

  it.each([
    ['D01', { replicates: '1.5' }, '重複次數必須是整數。'],
    ['D05', { runs: 'x' }, '試驗次數必須是整數。'],
    ['D06', { total: '' }, '配方總量必須是數值。'],
    ['D10', { alpha: 'custom', customAlpha: 'x' }, '軸點距離必須是數值。'],
  ])('rejects bad numbers for %s', (method, change, message) => {
    expect(() => buildOptions(method, { ...DEFAULTS, ...change }, 3)).toThrow(message)
  })

  it('combines components with other factors', () => {
    const options = {
      design: 'combined', total: 100, model: 'quadratic', interactions: false, criterion: 'I', runs: 16, repeats: 3,
    }
    expect(buildOptions('D06', formFrom('D06', options), 5, true)).toEqual({ ...options, replicates: 1, randomize: true })
    expect(formFrom('D06', options).mixture).toBe(DEFAULTS.mixture)
  })

  // The same options as the recommendations of the server.
  it.each([
    ['D01', { replicates: 2 }],
    ['D02', { center_points: 3 }],
    ['D03', { replicates: 2 }],
    ['D04', { order: 2, center_points: 3 }],
    ['D05', { model: 'linear', interactions: false, criterion: 'D', runs: 9, repeats: 2 }],
    ['D06', { total: 100, model: 'quadratic', center_points: 3, design: 'simplex_lattice', degree: 2 }],
    ['D06', { total: 1, model: 'linear', center_points: 3, design: 'extreme_vertices' }],
    ['D07', { runs: 13 }],
    ['D08', { stage: 'first_order', center_points: 4 }],
    ['D09', { center_points: 3 }],
    ['D10', { alpha: 'face', scaling: 'circumscribed', center_points: 3, fraction: 1 }],
  ])('keeps a recommendation for %s when it fills in the form', (method, options) => {
    expect(buildOptions(method, formFrom(method, options), 6)).toMatchObject(options)
  })
})
