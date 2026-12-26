import { useMemo, useState } from 'react'
import type { Data } from 'plotly.js'
import { post, type Analysis, type Design, type Setting, type Surface } from '../api'
import { num, withUnit } from '../format'
import { useLoad } from '../hooks'
import { Chart, escapeText } from './Chart'
import { Card, ErrorBox, Field, Loading } from './ui'

const BLUES = ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e']

export function SurfaceCard({ analysis, design }: { analysis: Analysis; design: Design }) {
  const names = Object.keys(analysis.data[0].actual)
  const continuous = names.filter((name) => name in analysis.result.coding)
  const [axes, setAxes] = useState({ x: continuous[0], y: continuous[1] })
  const [fixed, setFixed] = useState<Record<string, Setting>>({})
  const mixture = analysis.result.mixture
  const limits = analysis.result.constraints
  const rest = names.filter((name) => name !== axes.x && name !== axes.y)
  // Only components can make up the rest of the total.
  const components = mixture ? (mixture.components ?? names) : []
  const spare = rest.filter((name) => components.includes(name))
  const [chosen, setBalance] = useState(spare[0])
  const balance = spare.includes(chosen) ? chosen : spare[0]
  const others = rest.filter((name) => name !== balance)
  const settings = Object.fromEntries(
    others.filter((name) => name in fixed).map((name) => [name, fixed[name]]),
  )
  const body = { ...axes, fixed: settings, ...(balance && { balance }) }
  const surface = useLoad(JSON.stringify(body), () =>
    post<Surface>(`analysis/${analysis.analysis_id}/surface`, body),
  )
  const label = `${analysis.response}預測值`
  const xName = withUnit(axes.x, design.factors)
  const yName = withUnit(axes.y, design.factors)

  const chart = useMemo(() => {
    if (!surface.data) return null
    const { x, y, predicted } = surface.data
    const contour = {
      type: 'contour',
      x,
      y,
      z: predicted,
      colorscale: BLUES.map((color, i) => [i / (BLUES.length - 1), color]),
      contours: { coloring: 'heatmap', showlabels: false },
      line: { color: '#ffffff', width: 1 },
      colorbar: { title: { text: '預測值' }, thickness: 14, outlinewidth: 0 },
      hovertemplate:
        `預測值 <b>%{z:.4~g}</b><br>${escapeText(axes.x)} %{x:.4~g}` +
        `<br>${escapeText(axes.y)} %{y:.4~g}<extra></extra>`,
    } as unknown as Data
    const layout = {
      xaxis: { title: { text: escapeText(xName) }, showgrid: false },
      yaxis: { title: { text: escapeText(yName) }, showgrid: false },
    }
    return { data: [contour], layout }
  }, [surface.data, axes.x, axes.y, xName, yName])

  const axisSelect = (axis: 'x' | 'y', other: 'x' | 'y') => (
    <select
      value={axes[axis]}
      onChange={(event) => {
        const value = event.target.value
        // Choosing the other axis's factor swaps the two.
        setAxes(
          (value === axes[other] ? { [axis]: value, [other]: axes[axis] } : { ...axes, [axis]: value }) as typeof axes,
        )
      }}
    >
      {continuous.map((name) => (
        <option key={name}>{name}</option>
      ))}
    </select>
  )

  /** Design settings within the tested range, plus the center used by default. */
  const options = (name: string): Setting[] => {
    const tested = analysis.data.map((row) => row.actual[name])
    if (!(name in analysis.result.coding)) return [...new Set(tested)]
    // Offer the design's round settings; actual proportions may differ in every batch.
    const [low, high] = [Math.min(...(tested as number[])), Math.max(...(tested as number[]))]
    const values = design.design_matrix
      .map((run) => run.actual[name] as number)
      .filter((value) => value >= low && value <= high)
    const center = Number(analysis.result.coding[name].center.toPrecision(12))
    return [...new Set(components.includes(name) ? values : [...values, center])].sort((a, b) => a - b)
  }

  return (
    <Card
      title={`反應曲面：${label}`}
      note={`顏色越深，模型預測值越高。${
        balance ? `其餘用量由${balance}補足總量，空白處是不可行的配方${components.length < names.length ? '，或離試驗點太遠' : ''}。` : limits ? '空白處不符合限制或離試驗點太遠，不提供預測。' : '空白處離試驗點太遠，不提供預測。'
      }這是模型預測值，不是實測值，採用前請做確認試驗。`}
    >
      <div className="form">
        <Field label="橫軸">{axisSelect('x', 'y')}</Field>
        <Field label="縱軸">{axisSelect('y', 'x')}</Field>
        {balance && spare.length > 1 && (
          <Field label="補足總量的成分">
            <select value={balance} onChange={(event) => setBalance(event.target.value)}>
              {spare.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </Field>
        )}
        {others.map((name) => {
          const value = fixed[name] ?? surface.data?.fixed[name]
          const choices = options(name)
          if ((mixture || limits) && typeof value === 'number' && !choices.includes(value)) choices.unshift(value)
          const index = choices.findIndex((choice) =>
            typeof choice === 'number' && typeof value === 'number'
              ? Math.abs(choice - value) < 1e-9 * Math.max(1, Math.abs(choice))
              : choice === value,
          )
          return (
            <Field key={name} label={`固定 ${withUnit(name, design.factors)}`}>
              <select
                value={index}
                onChange={(event) => setFixed({ ...fixed, [name]: choices[Number(event.target.value)] })}
              >
                {index < 0 && <option value={-1}>…</option>}
                {choices.map((choice, i) => (
                  <option key={i} value={i}>
                    {typeof choice === 'number' ? num(choice, 6) : choice}
                  </option>
                ))}
              </select>
            </Field>
          )
        })}
      </div>
      {chart ? (
        <Chart {...chart} label={`${label}等高線圖`} height={440} />
      ) : surface.error ? (
        <ErrorBox error={surface.error} />
      ) : (
        <div style={{ height: 440 }}>
          <Loading error={null} />
        </div>
      )}
    </Card>
  )
}
