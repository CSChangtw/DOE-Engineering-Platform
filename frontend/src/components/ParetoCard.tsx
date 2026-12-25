import { useMemo, useState } from 'react'
import type { Data } from 'plotly.js'
import type { Optimization, Setting } from '../api'
import { num } from '../format'
import { Chart, COLORS, escapeText } from './Chart'
import { Card, Field } from './ui'

const show = (value: Setting) => (typeof value === 'number' ? num(value) : value)

export function ParetoCard({ optimization }: { optimization: Optimization }) {
  const { solution, pareto } = optimization
  const criteria = solution.criteria
  const objectives = criteria.flatMap((item, index) => (item.goal === 'range' ? [] : [index]))
  const [axes, setAxes] = useState({ x: objectives[1], y: objectives[0] })
  const title = (index: number) => {
    const { name, unit } = criteria[index]
    return unit ? `${name}（${unit}）` : name
  }

  const chart = useMemo(() => {
    const hover = (settings: Record<string, Setting>, values: number[]) =>
      [
        ...objectives.map((i) => `${escapeText(criteria[i].name)} <b>${num(values[i])}</b>`),
        ...Object.entries(settings).map(([name, value]) => `${escapeText(name)} ${escapeText(show(value))}`),
      ].join('<br>')
    const best = criteria.map((item) => item.value)
    const data: Data[] = [
      {
        type: 'scatter',
        mode: 'markers',
        x: pareto.map((point) => point.values[axes.x]),
        y: pareto.map((point) => point.values[axes.y]),
        marker: { color: COLORS.series, size: 9, line: { color: COLORS.surface, width: 2 } },
        hovertext: pareto.map((point) => hover(point.settings, point.values)),
        hoverinfo: 'text',
      },
      {
        type: 'scatter',
        mode: 'text+markers',
        x: [best[axes.x]],
        y: [best[axes.y]],
        text: ['建議解'],
        textposition: 'top center',
        textfont: { color: COLORS.ink, size: 13 },
        cliponaxis: false,
        marker: { color: COLORS.ink, size: 13, symbol: 'diamond', line: { color: COLORS.surface, width: 2 } },
        hovertext: [`建議解<br>${hover(solution.settings, best)}`],
        hoverinfo: 'text',
      },
    ]
    const layout = {
      margin: { l: 56, r: 28, t: 32, b: 48 },
      xaxis: { title: { text: escapeText(title(axes.x)) } },
      yaxis: { title: { text: escapeText(title(axes.y)) } },
    }
    return { data, layout }
  }, [optimization, axes])

  const select = (axis: 'x' | 'y', other: 'x' | 'y') => (
    <select
      value={axes[axis]}
      onChange={(event) => {
        const value = Number(event.target.value)
        // Choosing the other axis's item swaps the two.
        setAxes(
          (value === axes[other] ? { [axis]: value, [other]: axes[axis] } : { ...axes, [axis]: value }) as typeof axes,
        )
      }}
    >
      {objectives.map((index) => (
        <option key={index} value={index}>
          {title(index)}
        </option>
      ))}
    </select>
  )

  return (
    <Card
      title="取捨關係（Pareto 前緣）"
      note={
        '圖上每一點都符合要求，而且無法在不犧牲其他項目的情況下再改善任何一項。數值為模型或公式計算結果，不是實測值。' +
        (objectives.length > 2 ? '目標超過兩項時，圖上只顯示其中兩項的關係。' : '')
      }
    >
      <div className="form">
        <Field label="橫軸">{select('x', 'y')}</Field>
        <Field label="縱軸">{select('y', 'x')}</Field>
      </div>
      <Chart {...chart} label="Pareto 前緣散佈圖" height={400} />
      <details>
        <summary>各組合的數值</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {Object.keys(solution.settings).map((name) => (
                  <th key={name} className="number">
                    {name}
                  </th>
                ))}
                {criteria.map((_, index) => (
                  <th key={index} className="number">
                    {title(index)}
                  </th>
                ))}
                <th className="number">整體滿意度</th>
              </tr>
            </thead>
            <tbody>
              {pareto.map((point, index) => (
                <tr key={index}>
                  {Object.values(point.settings).map((value, i) => (
                    <td key={i} className="number">
                      {show(value)}
                    </td>
                  ))}
                  {point.values.map((value, i) => (
                    <td key={i} className="number">
                      {num(value)}
                    </td>
                  ))}
                  <td className="number">{num(point.desirability, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Card>
  )
}
