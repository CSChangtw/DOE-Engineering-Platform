import { get, type Measurement } from './api'

/** One measured property at one age. */
export interface Dataset {
  key: string
  response: string
  age_days: number
  unit: string | null
  rows: Measurement[]
}

export async function loadMeasurements(id: string): Promise<Measurement[]> {
  const size = 10_000
  const rows: Measurement[] = []
  for (;;) {
    const page = await get<Measurement[]>(
      `responses?design_id=${id}&include_superseded=true&limit=${size}&offset=${rows.length}`,
    )
    rows.push(...page)
    if (page.length < size) return rows
  }
}

export function group(rows: Measurement[]): Dataset[] {
  const sets = new Map<string, Dataset>()
  for (const row of rows) {
    const key = JSON.stringify([row.response, row.age_days])
    const { response, age_days, unit } = row
    if (!sets.has(key)) sets.set(key, { key, response, age_days, unit, rows: [] })
    sets.get(key)!.rows.push(row)
  }
  return [...sets.values()]
}

/** A test for rows that no later correction has replaced. */
export function latestOnly(dataset: Dataset): (row: Measurement) => boolean {
  const key = (row: Measurement) => JSON.stringify([row.run_order, row.batch, row.specimen])
  const versions = new Map<string, number>()
  for (const row of dataset.rows) {
    versions.set(key(row), Math.max(versions.get(key(row)) ?? 0, row.version))
  }
  return (row) => versions.get(key(row)) === row.version
}
