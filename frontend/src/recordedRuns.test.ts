import { describe, expect, it } from 'vitest'
import type { FactorSpec } from './api'
import { parseRuns } from './recordedRuns'

const factors: FactorSpec[] = [
  { name: '水膠比', type: 'continuous', levels: [0.24, 0.22, 0.2] },
  { name: '砂率', type: 'continuous', unit: '%', low: 32, high: 36 },
  { name: '養護', type: 'categorical', levels: ['水養', '蒸養'] },
]
const first = { 水膠比: 0.24, 砂率: 32, 養護: '水養' }
const second = { 水膠比: 0.2, 砂率: 36, 養護: '蒸養' }

describe('recorded runs', () => {
  it.each(['0.24\t32\t水養\r\n0.2\t36\t蒸養\r\n', '0.24, 32, 水養\n\n0.2，36，蒸養', '0.24 32 水養\n0.2  36 蒸養'])(
    'reads columns in the order of the factors: %j',
    (text) => expect(parseRuns(text, factors, false)).toEqual([first, second]),
  )

  it('matches a header by name and ignores other columns', () => {
    const text = '序號\t砂率/%\t養護\t水膠比\t強度\n1\t32\t水養\t0.24\t105.7\n2\t36\t蒸養\t0.2\t117.3'
    expect(parseRuns(text, factors, false)).toEqual([first, second])
  })

  it('reads level numbers in the order the levels were listed', () => {
    expect(parseRuns('1 1 1\n3 2 2', factors, true)).toEqual([first, second])
  })

  it.each([
    ['', false, '請貼上'],
    ['0.24\t32', false, '第 1 組有 2 欄'],
    ['0.24\t\t水養', false, '「砂率」是空白'],
    ['0.24 abc 水養', false, '必須是數值'],
    ['1 3 1', true, '水準代號應為 1 至 2'],
    ['0 1 1', true, '水準代號應為 1 至 3'],
    ['水膠比\t砂率\n0.24\t32', false, '標題列找不到「養護」'],
  ])('explains what is wrong with %j', (text, byLevel, message) => {
    expect(() => parseRuns(text, factors, byLevel)).toThrow(message)
  })
})
