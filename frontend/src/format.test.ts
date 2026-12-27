import { describe, expect, it } from 'vitest'
import { age, interval, num, parseNumber, pText, pValue, withUnit } from './format'

describe('numbers', () => {
  it.each([
    [null, '—'],
    [0, '0'],
    [0.123456, '0.1235'],
    [-12.3456, '-12.35'],
    [2350.27, '2350.27'],
    [0.00001234, '1.23e-5'],
    [12345678, '1.23e+7'],
    [50, '50'],
  ])('shows %s as %s', (value, text) => expect(num(value)).toBe(text))

  it('never shows a tiny p value as zero', () => {
    expect(pValue(0.00001)).toBe('<0.0001')
    expect(pValue(0.05)).toBe('0.0500')
    expect(pValue(null)).toBe('—')
    expect(pText(0.00001)).toBe('p < 0.0001')
    expect(pText(0.05)).toBe('p = 0.0500')
  })

  it('tells blank from invalid input', () => {
    expect(parseNumber('  ')).toBeNull()
    expect(parseNumber(' 0.35 ')).toBe(0.35)
    expect(parseNumber('0')).toBe(0)
    expect(parseNumber('18x')).toBeNaN()
    expect(parseNumber('1,5')).toBeNaN()
  })
})

it('labels ages, intervals and units', () => {
  expect(age(0)).toBe('新拌')
  expect(age(28)).toBe('28 天')
  expect(interval([1.23456, 2])).toBe('1.235 至 2')
  expect(interval(null)).toBe('—')
  const factors = [{ name: '爐石粉', type: 'continuous' as const, unit: '%' }]
  expect(withUnit('爐石粉', factors)).toBe('爐石粉（%）')
  expect(withUnit('其他', factors)).toBe('其他')
})
