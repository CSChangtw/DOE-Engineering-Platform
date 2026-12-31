import { useMemo } from 'react'
import type { Data } from 'plotly.js'
import { get, type Design, type SignalAnalysis } from '../api'
import { Chart, COLORS, escapeText } from '../components/Chart'
import { Card, Loading, Tile, Warnings } from '../components/ui'
import { age, by, date, num, pValue, SIGNAL_GOALS, withUnit } from '../format'
import { useLoad } from '../hooks'

const REPLICATION = {
  batch: '獨立拌次的平均值',
  specimen: '同一組合的各試體',
  none: '單一數據（沒有變異資訊）',
}

const level = (value: number | string) => (typeof value === 'number' ? num(value, 6) : value)

type LevelFactor = SignalAnalysis['result']['factors'][number]

function bestLevels(factor: LevelFactor): string {
  const ties = factor.ties?.length ? factor.ties : [factor.best]
  if (ties.length === factor.levels.length) return '無差異'
  return ties.map(level).join('、') + (ties.length > 1 ? '（並列）' : '')
}

function LevelChart({ analysis, design }: { analysis: SignalAnalysis; design: Design }) {
  const chart = useMemo(() => {
    const { factors, runs } = analysis.result
    const mean = runs.reduce((sum, run) => sum + run.signal_to_noise, 0) / runs.length
    const data = factors.map((factor) => {
      const name = escapeText(withUnit(factor.name, design.factors))
      return {
        type: 'scatter',
        mode: 'lines+markers',
        // Two rows of labels: the level, and the factor it belongs to.
        x: [factor.levels.map(() => name), factor.levels.map((item) => escapeText(level(item.level)))],
        y: factor.levels.map((item) => item.signal_to_noise),
        line: { color: COLORS.series, width: 2 },
        marker: { color: COLORS.series, size: 9, line: { color: COLORS.surface, width: 2 } },
        hovertext: factor.levels.map(
          (item) =>
            `<b>${num(item.signal_to_noise)} dB</b><br>${name} ${escapeText(level(item.level))}` +
            `<br>實測平均 ${num(item.mean)}`,
        ),
        hoverinfo: 'text',
      } as unknown as Data
    })
    const layout = {
      margin: { l: 56, r: 20, t: 12, b: 70 },
      xaxis: { type: 'multicategory' as never, showgrid: false },
      yaxis: { title: { text: '平均 S/N 比（dB）' } },
      shapes: [
        {
          type: 'line' as const,
          xref: 'paper' as const,
          x0: 0,
          x1: 1,
          y0: mean,
          y1: mean,
          line: { color: COLORS.muted, width: 1.5, dash: 'dash' as const },
        },
      ],
    }
    return { data, layout }
  }, [analysis, design])
  return <Chart {...chart} label="各因子水準的平均 S/N 比" height={360} />
}

export function SignalPage({ id }: { id: string }) {
  const { data, error } = useLoad(id, async () => {
    const analysis = await get<SignalAnalysis>(`signal-to-noise/${id}`)
    return { analysis, design: await get<Design>(`designs/${analysis.design_id}`) }
  })
  if (!data) return <Loading error={error} />
  const { analysis, design } = data
  const { factors, optimum, anova, runs, replication, warnings } = analysis.result
  const ranked = [...factors].sort((a, b) => a.rank - b.rank)
  const depth = Math.max(...factors.map((factor) => factor.levels.length))
  const names = Object.keys(runs[0].settings)
  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${design.project_id}`}>{design.project_id}</a> /{' '}
        <a href={`#/designs/${design.design_id}/analysis`}>{design.design_id}</a> / {id}
      </div>
      <h1>
        {analysis.response}（{age(analysis.age_days)}）S/N 比
      </h1>
      <p className="note">
        {SIGNAL_GOALS[analysis.goal]}；以{REPLICATION[replication]}計算；分析於 {date(analysis.created_at)}
        {by(analysis.created_by)}
      </p>
      <div className="tiles">
        <Tile label="影響最大的因子" value={ranked.filter((factor) => factor.rank === 1).map((factor) => factor.name).join('、')} hint={`變異量 Δ ${num(ranked[0].delta, 3)} dB`} />
        <Tile label="建議組合的預測 S/N 比" value={`${num(optimum.signal_to_noise)} dB`} hint="模型預測值，非實測" />
        <Tile label="建議組合的預測平均" value={num(optimum.mean)} hint="模型預測值，非實測" />
      </div>
      <Warnings items={warnings} />
      <Card
        title="S/N 比最高的水準組合"
        note={
          optimum.tested
            ? '此組合已在試驗中做過，請與實測值比對。'
            : '此組合沒有實際試驗過，採用前請做確認試驗。'
        }
      >
        <ul>
          {Object.entries(optimum.settings).map(([name, value]) => (
            <li key={name}>
              {withUnit(name, design.factors)}：<strong>{level(value)}</strong>
            </li>
          ))}
        </ul>
        {analysis.goal === 'nominal' && (
          <p className="note">望目特性先選變異小的水準，再用對 S/N 比影響小的因子把平均值調到目標。</p>
        )}
      </Card>
      <Card title="各水準的平均 S/N 比" note="S/N 比越高越好；線越陡，因子影響越大。虛線為總平均。">
        <LevelChart analysis={analysis} design={design} />
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>因子</th>
                {Array.from({ length: depth }, (_, i) => (
                  <th className="number" key={i}>
                    水準 {i + 1}
                  </th>
                ))}
                <th className="number">變異量 Δ</th>
                <th className="number">排名</th>
                <th>最佳水準</th>
              </tr>
            </thead>
            <tbody>
              {factors.map((factor) => (
                <tr key={factor.name}>
                  <td>{withUnit(factor.name, design.factors)}</td>
                  {Array.from({ length: depth }, (_, i) => {
                    const item = factor.levels[i]
                    return (
                      <td className="number" key={i}>
                        {item && `${num(item.signal_to_noise)}（${level(item.level)}）`}
                      </td>
                    )
                  })}
                  <td className="number">{num(factor.delta, 3)}</td>
                  <td className="number">{factor.rank}</td>
                  <td>{bestLevels(factor)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note">括號內為因子的水準值，單位 dB。</p>
      </Card>
      <Card title="S/N 比變異數分析">
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>來源</th>
                <th className="number">自由度</th>
                <th className="number">平方和</th>
                <th className="number">均方</th>
                <th className="number">F 值</th>
                <th className="number">p 值</th>
                <th className="number">貢獻率（%）</th>
              </tr>
            </thead>
            <tbody>
              {anova.map((row, index) => (
                <tr key={index}>
                  <td>{row.source}</td>
                  <td className="number">{row.df}</td>
                  <td className="number">{num(row.ss)}</td>
                  <td className="number">{num(row.ms)}</td>
                  <td className="number">{num(row.f)}</td>
                  <td className="number">{pValue(row.p)}</td>
                  <td className="number">{num(row.contribution, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="各組合的數據">
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {names.map((name) => (
                  <th className="number" key={name}>
                    {withUnit(name, design.factors)}
                  </th>
                ))}
                <th>計算所用的實測值</th>
                <th className="number">平均</th>
                <th className="number">標準差</th>
                <th className="number">S/N 比（dB）</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run, index) => (
                <tr key={index}>
                  {names.map((name) => (
                    <td className="number" key={name}>
                      {level(run.settings[name])}
                    </td>
                  ))}
                  <td>{run.values.map((value) => num(value, 6)).join('、')}</td>
                  <td className="number">{num(run.mean)}</td>
                  <td className="number">{num(run.std, 3)}</td>
                  <td className="number">{num(run.signal_to_noise)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note" style={{ overflowWrap: 'anywhere' }}>
          數據雜湊 {analysis.trace.input_data_hash}
        </p>
      </Card>
    </>
  )
}
