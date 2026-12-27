import { get, type Analysis, type AnovaRow, type Design, type Interpretation, type TestResult } from '../api'
import { DiagnosticCharts, EffectsChart } from '../components/AnalysisCharts'
import { InterpretationCard } from '../components/InterpretationCard'
import { SurfaceCard } from '../components/SurfaceCard'
import { PathCard, StationaryCard } from '../components/SurfaceReading'
import { Card, Loading, Tile, Warnings } from '../components/ui'
import { age, by, date, MODELS, num, pText, pValue } from '../format'
import { useLoad } from '../hooks'

function AnovaTable({ analysis }: { analysis: Analysis }) {
  const { anova, lack_of_fit: lack } = analysis.result
  const rows: (AnovaRow & { indent?: boolean })[] = []
  for (const row of anova) {
    const summary = ['區集', '模型', '殘差', '總和（校正）'].includes(row.source)
    rows.push({ ...row, indent: !summary })
    if (row.source === '殘差') {
      if (lack.lack_of_fit) rows.push({ ...lack.lack_of_fit, indent: true })
      if (lack.pure_error) rows.push({ source: '純誤差', ...lack.pure_error, f: null, p: null, indent: true })
    }
  }
  return (
    <>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>來源</th>
              <th className="number">自由度</th>
              <th className="number">調整後平方和</th>
              <th className="number">均方</th>
              <th className="number">F 值</th>
              <th className="number">p 值</th>
              <th>判讀（α = 0.05）</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index} className={row.indent ? 'indent' : undefined}>
                <td>{row.source}</td>
                <td className="number">{row.df}</td>
                <td className="number">{num(row.ss)}</td>
                <td className="number">{num(row.ms)}</td>
                <td className="number">{num(row.f)}</td>
                <td className="number">{pValue(row.p)}</td>
                <td>{row.p === null ? '' : row.p < 0.05 ? '顯著' : '不顯著'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {lack.note && <p className="note">失適性：{lack.note}</p>}
    </>
  )
}

function CoefficientTable({ analysis }: { analysis: Analysis }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>模型項</th>
            <th className="number">係數</th>
            <th className="number">標準誤</th>
            <th className="number">t 值</th>
            <th className="number">p 值</th>
            <th className="number">95% 下限</th>
            <th className="number">95% 上限</th>
            <th className="number">VIF</th>
          </tr>
        </thead>
        <tbody>
          {analysis.result.coefficients.map((row, index) => (
            <tr key={index}>
              <td>{row.term}</td>
              <td className="number">{num(row.estimate)}</td>
              <td className="number">{num(row.std_error)}</td>
              <td className="number">{num(row.t)}</td>
              <td className="number">{pValue(row.p)}</td>
              <td className="number">{num(row.ci_low)}</td>
              <td className="number">{num(row.ci_high)}</td>
              <td className="number">{num(row.vif, 3)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ObservationTable({ analysis }: { analysis: Analysis }) {
  const names = Object.keys(analysis.data[0].actual)
  const observations = analysis.result.diagnostics.observations
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th className="number">試驗順序</th>
            <th>拌次</th>
            {names.map((name) => (
              <th key={name} className="number">
                {name}
              </th>
            ))}
            <th className="number">試體數</th>
            <th className="number">實測平均</th>
            <th className="number">模型預測值</th>
            <th className="number">殘差</th>
            <th className="number">外部標準化殘差</th>
            <th className="number">槓桿值</th>
            <th className="number">Cook 距離</th>
          </tr>
        </thead>
        <tbody>
          {analysis.data.map((row, index) => (
            <tr key={index}>
              <td className="number">{row.run_order}</td>
              <td>{row.batch}</td>
              {names.map((name) => {
                const value = row.actual[name]
                return (
                  <td key={name} className="number">
                    {typeof value === 'number' ? num(value, 6) : value}
                  </td>
                )
              })}
              <td className="number">{row.specimens.length}</td>
              <td className="number">{num(row.mean)}</td>
              <td className="number">{num(observations[index].fitted)}</td>
              <td className="number">{num(observations[index].residual, 3)}</td>
              <td className="number">{num(observations[index].externally_studentized, 3)}</td>
              <td className="number">{num(observations[index].leverage, 3)}</td>
              <td className="number">{num(observations[index].cooks_distance, 3)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function testLine(name: string, test: TestResult | null, concern: string): string {
  if (!test) return `${name}：無法檢定。`
  const verdict = test.p < 0.05 ? concern : '沒有發現明顯問題'
  return `${name}（${test.test}）：${pText(test.p)}，${verdict}。`
}

export function AnalysisPage({ id }: { id: string }) {
  const { data, error } = useLoad(id, async () => {
    const [analysis, reading] = await Promise.all([
      get<Analysis>(`analysis/${id}`),
      get<Interpretation>(`analysis/${id}/interpretation`),
    ])
    return { analysis, reading, design: await get<Design>(`designs/${analysis.design_id}`) }
  })
  if (!data) return <Loading error={error} />
  const { analysis, reading, design } = data
  const { summary, descriptive, coding, diagnostics, cross_validation: cv } = analysis.result
  const model = analysis.request.model
  const coded = Object.keys(coding)
  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${design.project_id}`}>{design.project_id}</a> /{' '}
        <a href={`#/designs/${design.design_id}/analysis`}>{design.design_id}</a> / {id}
      </div>
      <h1>
        {analysis.response}（{age(analysis.age_days)}）
      </h1>
      <p className="note">
        {MODELS[model.type]}
        {analysis.result.mixture
          ? ` Scheffé 配方模型${
              analysis.result.mixture.components
                ? `加上其他因子，${model.include_interactions ? '含' : '不含'}交互作用`
                : ''
            }`
          : !model.include_interactions || model.interactions?.length === 0
            ? '模型，不含交互作用'
            : model.interactions
              ? `模型，含交互作用 ${model.interactions.map((pair) => pair.join('×')).join('、')}`
              : '模型，含二因子交互作用'}
        {analysis.result.measured_batches ? `；${analysis.result.measured_batches} 個拌次使用實際配比` : ''}；分析於{' '}
        {date(analysis.created_at)}
        {by(analysis.created_by)}
      </p>
      <div className="tiles">
        <Tile label="獨立拌次" value={String(summary.observations)} hint={`試體 ${descriptive.specimens} 個`} />
        <Tile label="調整 R²" value={num(summary.adjusted_r2, 3)} hint={`R² ${num(summary.r2, 3)}`} />
        <Tile label="預測 R²" value={num(cv.predicted_r2, 3)} hint="逐一排除拌次驗證" />
        <Tile label="模型標準誤" value={num(summary.rmse, 3)} hint={`平均值 ${num(descriptive.mean)}`} />
      </div>
      <InterpretationCard reading={reading} />
      <Warnings items={analysis.result.warnings} />
      <Card
        title="變異數分析（ANOVA）"
        note={
          '統計顯著只表示不太可能是隨機誤差，不代表影響大到有工程意義；請同時看係數大小。' +
          (analysis.result.mixture?.components && model.include_interactions
            ? '其他因子的列檢定它在所有配方下的影響；「配方×因子」檢定這個影響是否隨配方改變。'
            : '')
        }
      >
        <AnovaTable analysis={analysis} />
      </Card>
      {!analysis.result.mixture && <EffectsChart analysis={analysis} />}
      {coded.length >= 2 && <SurfaceCard analysis={analysis} design={design} />}
      <StationaryCard analysis={analysis} design={design} />
      <PathCard analysis={analysis} design={design} />
      <Card
        title="迴歸係數"
        note={
          coded.length > 0 && (
            <>
              連續因子使用編碼值：
              {coded
                .map((name) => `${name} = ${num(coding[name].center)} + ${num(coding[name].unit)} × 編碼值`)
                .join('；')}
              。
              {analysis.result.mixture &&
                (analysis.result.mixture.components
                  ? '成分的係數是其他成分都取最少用量、其他因子在中心時的預測值（可能超出該成分的上限），不單獨檢定；成分相乘的項為正值，表示混合後高於按比例平均；「成分×其他因子」的項是該成分用量最多時，那個因子的影響。'
                  : '成分的係數是其他成分都取最少用量時的預測值（可能超出該成分的上限），不單獨檢定；「×」項為正值表示混合後高於按比例平均。')}
            </>
          )
        }
      >
        <CoefficientTable analysis={analysis} />
      </Card>
      <DiagnosticCharts analysis={analysis} />
      <Card title="模型診斷" note="拌次少時這些檢定不容易發現問題，請搭配上方圖形判斷。">
        <ul>
          <li>{testLine('殘差常態性', diagnostics.normality, '殘差可能不符合常態分布')}</li>
          <li>{testLine('等變異性', diagnostics.equal_variance, '變異可能隨預測值改變')}</li>
          <li>
            拌次平均的標準差 {num(descriptive.std, 3)}
            {descriptive.within_batch_std !== null &&
              `；同拌次試體間標準差 ${num(descriptive.within_batch_std, 3)}`}
            。
          </li>
        </ul>
        <details>
          <summary>各拌次的實測值、預測值與診斷值</summary>
          <ObservationTable analysis={analysis} />
        </details>
      </Card>
      <Card title="分析紀錄">
        <ul>
          {analysis.request.exclude.map((item) => (
            <li key={item.response_id}>
              排除 {item.response_id}：{item.reason}
            </li>
          ))}
          <li>
            最小平方法；
            {Object.entries(analysis.trace.packages)
              .map(([name, version]) => `${name} ${version}`)
              .join('、')}
          </li>
          <li style={{ overflowWrap: 'anywhere' }}>數據雜湊 {analysis.trace.input_data_hash}</li>
        </ul>
      </Card>
    </>
  )
}
