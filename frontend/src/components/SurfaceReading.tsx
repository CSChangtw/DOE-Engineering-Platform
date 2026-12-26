import type { Analysis, Design, PathPoint } from '../api'
import { num, withUnit } from '../format'
import { Card } from './ui'

const NATURE = {
  maximum: '最大值',
  minimum: '最小值',
  saddle: '鞍點：往不同方向會升高或降低，沒有單一最佳點',
}

/** Canonical analysis: where a quadratic surface levels off. */
export function StationaryCard({ analysis, design }: { analysis: Analysis; design: Design }) {
  const point = analysis.result.canonical
  if (!point) return null
  const names = Object.keys(point.settings)
  return (
    <Card title="駐點分析" note="二次曲面斜率為零的位置。這是模型預測值，不是實測值，採用前請做確認試驗。">
      {!point.inside && (
        <div className="notice warning" role="note">
          駐點在試驗範圍外，屬於外插，不可直接採用。範圍內的最佳配比請用「最佳化」尋找。
        </div>
      )}
      <ul>
        <li>
          類型：<strong>{NATURE[point.nature]}</strong>
        </li>
        <li>位置：{names.map((name) => `${withUnit(name, design.factors)} ${num(point.settings[name])}`).join('、')}</li>
        <li>預測值：{num(point.predicted)}</li>
        {point.ridge && <li>有方向的曲率接近零，沿該方向改變配比時，預測值變化不大。</li>}
      </ul>
      <details>
        <summary>特徵值與主軸方向</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th className="number">特徵值</th>
                {names.map((name) => (
                  <th className="number" key={name}>
                    {name}（編碼值）
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {point.axes.map((axis, index) => (
                <tr key={index}>
                  <td className="number">{num(axis.eigenvalue)}</td>
                  {names.map((name) => (
                    <td className="number" key={name}>
                      {num(axis.direction[name], 3)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Card>
  )
}

function PathTable({ title, points, design }: { title?: string; points: PathPoint[]; design: Design }) {
  const names = Object.keys(points[0].settings)
  return (
    <>
      {title && <h3>{title}</h3>}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th className="number">步</th>
              {names.map((name) => (
                <th className="number" key={name}>
                  {withUnit(name, design.factors)}
                </th>
              ))}
              <th className="number">預測值</th>
              <th>試驗範圍</th>
            </tr>
          </thead>
          <tbody>
            {points.map((point, step) => (
              <tr key={step}>
                <td className="number">{step === 0 ? '中心' : step}</td>
                {names.map((name) => (
                  <td className="number" key={name}>
                    {num(point.settings[name])}
                  </td>
                ))}
                <td className="number">{num(point.predicted)}</td>
                <td>{point.inside ? '範圍內' : '外插'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

/** Steepest ascent and descent of a first-order model. */
export function PathCard({ analysis, design }: { analysis: Analysis; design: Design }) {
  const path = analysis.result.steepest
  if (!path) return null
  return (
    <Card
      title="改善方向（最陡路徑）"
      note={`每一步讓影響最大的「${path.base_factor}」改變半個編碼單位，其他因子按比例調整。沿路徑逐步試拌，直到結果不再改善，再以該處為中心做第二階段設計。`}
    >
      {!path.significant && (
        <div className="notice warning" role="note">
          沒有因子的主效應達統計顯著，路徑方向不可靠。
        </div>
      )}
      <PathTable title="提高反應值" points={path.ascent} design={design} />
      <details>
        <summary>降低反應值的路徑</summary>
        <PathTable points={path.descent} design={design} />
      </details>
      <p className="note">「外插」的預測值只供參考，須以實際試拌確認；路徑會在您設定的可行界限前停止，用量也不會變成負值。沒有填可行界限時，請自行判斷是否做得出來。</p>
    </Card>
  )
}
