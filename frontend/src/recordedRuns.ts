/** Settings of finished runs, pasted from a spreadsheet or typed. */

import { ApiError, type FactorSpec, type Setting } from './api'

function split(line: string): string[] {
  // Spreadsheets separate cells with tabs, which keeps empty cells and spaces inside a cell.
  if (line.includes('\t')) return line.split('\t').map((cell) => cell.trim())
  if (/[,，]/.test(line)) return line.split(/[,，]/).map((cell) => cell.trim())
  return line.trim().split(/\s+/)
}

/** A header may carry the unit: 爐石粉（%） or 爐石粉(%) or 爐石粉/%. */
const names = (cell: string, factor: FactorSpec) =>
  cell === factor.name ||
  (!!factor.unit && [`（${factor.unit}）`, `(${factor.unit})`, `/${factor.unit}`].some((unit) => cell === factor.name + unit))

/**
 * One object per run. With a header row, columns are matched by factor name and others are ignored;
 * without one, the columns must be the factors in the order shown on the page.
 * With `byLevel` the cells hold level numbers, 1 being the first level of the factor.
 */
export function parseRuns(text: string, factors: FactorSpec[], byLevel: boolean): Record<string, Setting>[] {
  const rows = text.split(/\r?\n/).filter((line) => line.trim()).map(split)
  if (rows.length === 0) throw new ApiError('請貼上或輸入試驗配比。')
  let columns = factors.map((_, index) => index)
  const header = factors.some((factor) => rows[0].some((cell) => names(cell, factor)))
  if (header) {
    columns = factors.map((factor) => {
      const found = rows[0].flatMap((cell, index) => (names(cell, factor) ? [index] : []))
      if (found.length !== 1)
        throw new ApiError(found.length ? `標題列有重複的「${factor.name}」。` : `標題列找不到「${factor.name}」。`)
      return found[0]
    })
    rows.shift()
  }
  return rows.map((cells, index) => {
    const run = `第 ${index + 1} 組`
    if (!header && cells.length !== factors.length)
      throw new ApiError(`${run}有 ${cells.length} 欄，應為 ${factors.length} 欄：${factors.map((f) => f.name).join('、')}。`)
    return Object.fromEntries(
      factors.map((factor, i): [string, Setting] => {
        const cell = cells[columns[i]] ?? ''
        const where = `${run}的「${factor.name}」`
        if (!cell) throw new ApiError(`${where}是空白。`)
        if (byLevel) {
          const levels = factor.levels ?? [factor.low!, factor.high!]
          const level = levels[Number(cell) - 1]
          if (level === undefined) throw new ApiError(`${where}填「${cell}」，水準代號應為 1 至 ${levels.length}。`)
          return [factor.name, level]
        }
        if (factor.type === 'categorical') return [factor.name, cell]
        const value = Number(cell)
        if (!Number.isFinite(value)) throw new ApiError(`${where}填「${cell}」，必須是數值。`)
        return [factor.name, value]
      }),
    )
  })
}
