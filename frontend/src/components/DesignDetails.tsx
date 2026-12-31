import type { DesignPreview } from '../api'
import { num, roman } from '../format'

const SOURCES = {
  u_table: '標準 U 表構造',
  u_star: '標準 U* 表構造',
  optimized: '自行搜尋產生，不是標準 U 表',
  constrained: '在符合限制的範圍內搜尋產生，不是標準 U 表',
}

function Orthogonality({ check }: { check: NonNullable<DesignPreview['details']['orthogonality']> }) {
  return (
    <>
      <p className="note">
        {check.terms.length} 個模型項兩兩{check.orthogonal ? '正交' : '不完全正交'}（標準化 XᵀX 的最大非對角項{' '}
        {num(check.max_off_diagonal)}）；矩陣秩 {check.rank}，條件數 {num(check.condition_number)}。
      </p>
      <details>
        <summary>資訊矩陣 XᵀX</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>模型項</th>
                {check.terms.map((term) => (
                  <th className="number" key={term}>
                    {term}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {check.xtx.map((row, i) => (
                <tr key={check.terms[i]}>
                  <td>{check.terms[i]}</td>
                  {row.map((value, j) => (
                    <td className="number" key={j}>
                      {num(value)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  )
}

/** How the design was constructed, for methods where that limits what can be concluded. */
export function DesignDetails({ details }: { details: DesignPreview['details'] }) {
  return (
    <>
      {details.constraints && (
        <p className="note">
          {details.outside_constraints ? '部分登錄的組合不符合限制' : '所有試驗組合都符合限制'}：{details.constraints.map((item) => item.label).join('；')}。
        </p>
      )}
      <MethodDetails details={details} />
    </>
  )
}

function MethodDetails({ details }: { details: DesignPreview['details'] }) {
  if (details.array) {
    return (
      <p className="note">
        直交表 {details.array}；
        {Object.entries(details.columns ?? {})
          .map(([name, column]) => `${name} 用第 ${column} 欄`)
          .join('、')}
        。
      </p>
    )
  }
  if (details.mixture && !details.optimality) {
    return <p className="note">每個配方的成分合計為 {details.mixture.total}。</p>
  }
  if (details.optimality) {
    const { criterion, candidates, repeats, d_efficiency, average_variance, max_variance } = details.optimality
    return (
      <p className="note">
        {details.mixture && `每個配方的成分（${details.mixture.components!.join('、')}）合計為 ${details.mixture.total}。`}
        以 {criterion}-optimal 準則從 {candidates} 個候選組合中選出，其中 {repeats} 次為重複點；D 效率{' '}
        {num(d_efficiency, 3)}%，平均預測變異 {num(average_variance, 3)}、最大 {num(max_variance, 3)}
        （以單一拌次的誤差變異為 1）。
      </p>
    )
  }
  if (details.uniformity) {
    const spread = details.uniformity
    return (
      <p className="note">
        來源：{SOURCES[spread.construction]}
        {spread.table && `，${spread.table}，生成元 ${spread.generators!.join('、')}`}；
        {spread.construction === 'constrained'
          ? `與可行範圍的能量距離 ${num(spread.energy_distance)}（隨機設計平均 ${num(spread.random_energy_distance)}`
          : `中心化 L2 偏差 ${num(spread.centered_l2)}（隨機設計平均 ${num(spread.random_centered_l2)}`}
        ，越小越均勻）；因子間最大相關係數{' '}
        {num(spread.max_correlation, 3)}。
      </p>
    )
  }
  return (
    <>
      <Aliases details={details} />
      {details.orthogonality && <Orthogonality check={details.orthogonality} />}
    </>
  )
}

function Aliases({ details }: { details: DesignPreview['details'] }) {
  if (!details.alias_chains) return null
  const shared = details.alias_chains.filter((chain) => chain.length > 1)
  return (
    <>
      <p className="note">
        解析度 {roman(details.resolution!)}；產生方式：{details.generators!.join('；')}。
      </p>
      {shared.length > 0 && (
        <details>
          <summary>互相混淆、無法分辨的效應（{shared.length} 組）</summary>
          <ul>
            {shared.map((chain) => (
              <li key={chain[0]}>{chain.join(' ＝ ')}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}
