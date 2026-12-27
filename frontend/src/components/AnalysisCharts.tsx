import { useMemo } from 'react'
import type { Data } from 'plotly.js'
import type { Analysis } from '../api'
import { num, pText } from '../format'
import { Chart, COLORS, escapeText } from './Chart'
import { Card } from './ui'

const MARKER = { color: COLORS.series, size: 9, line: { color: COLORS.surface, width: 2 } }

const REFERENCE = {
  mode: 'lines' as const,
  line: { color: COLORS.muted, width: 1.5, dash: '6px,4px' as never },
  hoverinfo: 'skip' as const,
}

const span = (values: number[]) => [Math.min(...values), Math.max(...values)]

export function EffectsChart({ analysis }: { analysis: Analysis }) {
  const chart = useMemo(() => {
    const rows = analysis.result.coefficients
      .filter((row) => row.term !== '截距' && !row.term.startsWith('區集['))
      .sort((a, b) => Math.abs(a.estimate) - Math.abs(b.estimate))
    const errors = rows.map((row) => (row.ci_high === null ? 0 : row.ci_high - row.estimate))
    const data: Data[] = [
      {
        type: 'scatter',
        mode: 'markers',
        x: rows.map((row) => row.estimate),
        y: rows.map((row) => escapeText(row.term)),
        error_x: { type: 'data', array: errors, color: COLORS.series, thickness: 2, width: 0 },
        marker: MARKER,
        hovertext: rows.map(
          (row) =>
            `<b>${num(row.estimate)}</b><br>${escapeText(row.term)}<br>` +
            `95% 信賴區間 ${num(row.ci_low)} 至 ${num(row.ci_high)}<br>${escapeText(pText(row.p))}`,
        ),
        hoverinfo: 'text',
      },
    ]
    const zero = { type: 'line', x0: 0, x1: 0, yref: 'paper', y0: 0, y1: 1 } as const
    const layout = {
      xaxis: { title: { text: '係數（編碼單位）' } },
      yaxis: { type: 'category' as const, showgrid: false },
      shapes: [{ ...zero, line: { color: COLORS.axis, width: 1 } }],
    }
    return { data, layout, height: 110 + rows.length * 32 }
  }, [analysis])
  return (
    <Card
      title="各模型項的影響"
      note="圓點為估計值，橫線為 95% 信賴區間；橫線跨過 0 表示證據不足以判定有影響。數值見下方係數表。"
    >
      <Chart {...chart} label="各模型項係數與 95% 信賴區間" />
    </Card>
  )
}

export function DiagnosticCharts({ analysis }: { analysis: Analysis }) {
  const charts = useMemo(() => {
    const observations = analysis.result.diagnostics.observations
    const names = analysis.data.map((row) => `試驗 ${row.run_order}／拌次 ${escapeText(row.batch)}`)
    const measured = analysis.data.map((row) => row.mean)
    const fitted = observations.map((row) => row.fitted)
    const residuals = observations.map((row) => row.residual)
    const scores = observations.map((row) => row.normal_score)
    const points = (x: number[], y: number[], xName: string, yName: string): Data => ({
      type: 'scatter',
      mode: 'markers',
      x,
      y,
      marker: MARKER,
      hovertext: names.map(
        (name, i) => `${yName} <b>${num(y[i])}</b><br>${xName} <b>${num(x[i])}</b><br>${name}`,
      ),
      hoverinfo: 'text',
    })
    const range = span([...measured, ...fitted])
    const spread = span(scores)
    const rmse = analysis.result.summary.rmse
    const axes = (x: string, y: string) => ({
      xaxis: { title: { text: x } },
      yaxis: { title: { text: y } },
    })
    return [
      {
        title: '實測值與模型預測值',
        note: '點越接近虛線（實測＝預測），模型越符合數據。',
        data: [
          { type: 'scatter', x: range, y: range, ...REFERENCE } as Data,
          points(fitted, measured, '預測值', '實測值'),
        ],
        layout: axes('模型預測值', '拌次平均實測值'),
      },
      {
        title: '殘差與預測值',
        note: '殘差應隨機散布在 0 上下；出現喇叭形或曲線時，模型假設可能不成立。',
        data: [
          { type: 'scatter', x: span(fitted), y: [0, 0], ...REFERENCE } as Data,
          points(fitted, residuals, '預測值', '殘差'),
        ],
        layout: axes('模型預測值', '殘差'),
      },
      {
        title: '殘差常態機率圖',
        note: '點大致沿虛線排列時，殘差接近常態分布。',
        data: [
          { type: 'scatter', x: spread, y: spread.map((s) => s * rmse), ...REFERENCE } as Data,
          points(scores, residuals, '常態分數', '殘差'),
        ],
        layout: axes('常態分數', '殘差'),
      },
    ]
  }, [analysis])
  return (
    <div className="columns">
      {charts.map((chart) => (
        <Card key={chart.title} title={chart.title} note={chart.note}>
          <Chart data={chart.data} layout={chart.layout} label={chart.title} />
        </Card>
      ))}
    </div>
  )
}
