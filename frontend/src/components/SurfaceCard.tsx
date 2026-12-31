import { useMemo, useRef, useState } from 'react'
import type { Data } from 'plotly.js'
import { post, type Analysis, type Design, type Setting, type Surface } from '../api'
import { num, withUnit } from '../format'
import { useLoad } from '../hooks'
import { Chart, escapeText, type View } from './Chart'
import { Card, ErrorBox, Field, Loading } from './ui'

const SCENE_AXIS = { gridcolor: '#d5d5d5', zeroline: false, showbackground: false, showspikes: false }

function canDraw3D(): boolean {
  const context = document.createElement('canvas').getContext('webgl')
  // Browsers allow few of these at once, so give it back.
  context?.getExtension('WEBGL_lose_context')?.loseContext()
  return context !== null
}

const BLUES = ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e']

export function SurfaceCard({ analysis, design }: { analysis: Analysis; design: Design }) {
  const names = Object.keys(analysis.data[0].actual)
  const continuous = names.filter((name) => name in analysis.result.coding)
  const [axes, setAxes] = useState({ x: continuous[0], y: continuous[1] })
  const [fixed, setFixed] = useState<Record<string, Setting>>({})
  const mixture = analysis.result.mixture
  const limits = analysis.result.constraints
  const [solid, setSolid] = useState(false)
  const [supported] = useState(canDraw3D)
  // A new value puts the camera back; otherwise the reader's angle stays when the data change.
  const [view, setView] = useState(1)
  const angle = useRef<View>(null)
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
    const colorscale = BLUES.map((color, i) => [i / (BLUES.length - 1), color])
    const hovertemplate =
      `預測值 <b>%{z:.4~g}</b><br>${escapeText(axes.x)} %{x:.4~g}` +
      `<br>${escapeText(axes.y)} %{y:.4~g}<extra></extra>`
    if (solid) {
      const plot = {
        type: 'surface',
        x,
        y,
        z: predicted,
        colorscale,
        hovertemplate,
        showscale: false, // the upright axis shows the values
        contours: { x: { highlight: false }, y: { highlight: false }, z: { show: true, color: '#ffffff', width: 1, highlight: false } },
        lighting: { ambient: 0.75, diffuse: 0.5, specular: 0.05 },
      } as unknown as Data
      // Step back on phones, where the chart is narrower than high.
      const back = window.innerWidth < 600 ? 1.7 : 1
      const layout = {
        margin: { l: 0, r: 0, t: 0, b: 0 },
        uirevision: view,
        scene: {
          dragmode: 'turntable' as const,
          aspectmode: 'manual' as const,
          aspectratio: { x: 1, y: 1, z: 0.7 },
          camera: { eye: { x: -1.35 * back, y: -1.35 * back, z: 0.8 * back }, center: { x: 0, y: 0, z: -0.12 } },
          xaxis: { ...SCENE_AXIS, title: { text: escapeText(xName) } },
          yaxis: { ...SCENE_AXIS, title: { text: escapeText(yName) } },
          zaxis: { ...SCENE_AXIS, title: { text: '預測值' } },
        },
      }
      return { data: [plot], layout }
    }
    const contour = {
      type: 'contour',
      x,
      y,
      z: predicted,
      colorscale,
      hovertemplate,
      contours: { coloring: 'heatmap', showlabels: false },
      line: { color: '#ffffff', width: 1 },
      colorbar: { title: { text: '預測值' }, thickness: 14, outlinewidth: 0 },
    } as unknown as Data
    const layout = {
      xaxis: { title: { text: escapeText(xName) }, showgrid: false },
      yaxis: { title: { text: escapeText(yName) }, showgrid: false },
    }
    return { data: [contour], layout }
  }, [surface.data, axes.x, axes.y, xName, yName, solid, view])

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
        <Field label="圖形">
          <select value={solid ? 'solid' : 'flat'} onChange={(event) => setSolid(event.target.value === 'solid')}>
            <option value="flat">等高線圖</option>
            <option value="solid" disabled={!supported}>
              3D 曲面（可旋轉）{!supported && '：此瀏覽器不支援'}
            </option>
          </select>
        </Field>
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
        <>
          <Chart
            {...chart}
            key={solid ? 'solid' : 'flat'}
            solid={solid}
            view={angle}
            label={`${label}${solid ? ' 3D 曲面圖' : '等高線圖'}`}
            height={440}
          />
          {solid && (
            <div className="actions">
              <button type="button" className="small" onClick={() => setView(view + 1)}>
                恢復視角
              </button>
              <span className="note">用滑鼠或手指拖曳旋轉；點選曲面可看數值。</span>
            </div>
          )}
        </>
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
