import { useState } from 'react'
import { get, post, type Design, type Mix } from '../api'
import { useLoad } from '../hooks'
import type { Dataset } from '../measurements'
import { MixGrid, type MixTarget } from './MixGrid'
import { Card, Loading, Warnings } from './ui'

/** Actual proportions of the design's own batches. */
export function DesignMixCard({ design, datasets }: { design: Design; datasets: Dataset[] }) {
  const id = design.design_id
  const mixes = useLoad(id, () => get<Mix[]>(`mixes?design_id=${id}`))
  const [saved, setSaved] = useState<{ count: number; warnings: string[] }>()
  if (design.factors.every((factor) => factor.type === 'categorical')) return null

  const targets = (): MixTarget[] => {
    const current = new Map(mixes.data!.map((mix) => [`${mix.run_order}/${mix.batch}`, mix.actual]))
    const batches = new Map<number, Set<string>>()
    const rows = [...datasets.flatMap((dataset) => dataset.rows), ...mixes.data!]
    for (const row of rows) {
      if (!batches.has(row.run_order)) batches.set(row.run_order, new Set())
      batches.get(row.run_order)!.add(row.batch)
    }
    // Before any data exists, offer the first batch of each run.
    return design.design_matrix.flatMap((run) =>
      [...(batches.get(run.run_order) ?? ['B1'])].map((batch) => {
        const key = `${run.run_order}/${batch}`
        return { key, label: `試驗 ${run.run_order}／${batch}`, planned: run.actual, current: current.get(key) }
      }),
    )
  }

  return (
    <Card
      title="實際配比"
      note="秤料後的實際值與設計不同時，請在此登錄；空白表示與淺色數字相同。分析時會以實際配比計算。"
    >
      {!mixes.data ? (
        <Loading error={mixes.error} />
      ) : (
        <details open={saved !== undefined}>
          <summary>{design.role === 'viewer' ? '查看' : '登錄'}實際配比（已登錄 {mixes.data.length} 個拌次）</summary>
          <MixGrid
            factors={design.factors}
            targets={targets()}
            readOnly={design.role === 'viewer'}
            onSave={async (rows, reason) => {
              const result = await post<{ imported: number; warnings: string[] }>('mixes/import', {
                design_id: id,
                reason,
                rows: rows.map(({ target, actual }) => {
                  const [run, ...batch] = target.key.split('/')
                  return { run_order: Number(run), batch: batch.join('/'), actual }
                }),
              })
              setSaved({ count: result.imported, warnings: result.warnings })
              await mixes.reload()
            }}
          />
          {saved && (
            <div className="notice success" role="status">
              已保存 {saved.count} 個拌次的實際配比。先前的分析不會改變，請重新執行分析。
            </div>
          )}
          <Warnings items={saved?.warnings ?? []} />
        </details>
      )}
    </Card>
  )
}
