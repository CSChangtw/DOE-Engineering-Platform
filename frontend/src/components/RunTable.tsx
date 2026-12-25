import type { FactorSpec, Run } from '../api'
import { num, POINT_TYPES, withUnit } from '../format'

export function RunTable({ runs, factors }: { runs: Run[]; factors: FactorSpec[] }) {
  const names = Object.keys(runs[0].actual)
  const blocked = runs[0].block !== null
  const shown = runs.slice(0, 500)
  return (
    <>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th className="number">試驗順序</th>
              {blocked && <th className="number">區集</th>}
              <th>類型</th>
              {names.map((name) => (
                <th key={name} className="number">
                  {withUnit(name, factors)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((run) => (
              <tr key={run.run_order}>
                <td className="number">{run.run_order}</td>
                {blocked && <td className="number">{run.block}</td>}
                <td>{POINT_TYPES[run.point_type] ?? run.point_type}</td>
                {names.map((name) => {
                  const value = run.actual[name]
                  return (
                    <td key={name} className="number">
                      {typeof value === 'number' ? num(value, 6) : value}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {runs.length > shown.length && (
        <p className="note">只顯示前 {shown.length} 列，完整內容請下載 Excel 表單。</p>
      )}
    </>
  )
}
