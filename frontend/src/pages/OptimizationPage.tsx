import { useState } from 'react'
import {
  ApiError,
  get,
  getAll,
  post,
  type Confirmation,
  type ConfirmationSummary,
  type Design,
  type Optimization,
  type Setting,
  type Solution,
} from '../api'
import { ConfirmationList } from '../components/ConfirmationList'
import { ParetoCard } from '../components/ParetoCard'
import { Card, ErrorBox, Field, Loading, Tile, Warnings } from '../components/ui'
import { by, date, GOALS, interval, num, parseNumber, withUnit } from '../format'
import { go, useAction, useLoad } from '../hooks'

/** Start a confirmation test at the given settings, or at the solution when omitted. */
function ConfirmButton({ id, label, settings }: { id: string; label: string; settings?: Record<string, Setting> }) {
  const action = useAction()
  return (
    <>
      <div className="actions">
        <button
          disabled={action.busy}
          onClick={() =>
            void action.run(async () => {
              const created = await post<Confirmation>('confirmations', { optimization_id: id, settings })
              go(`confirmations/${created.confirmation_id}`)
            })
          }
        >
          {label}
        </button>
      </div>
      <ErrorBox error={action.error} />
    </>
  )
}

function CriteriaTable({ solution, batches }: { solution: Solution; batches: number }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>項目</th>
            <th>要求</th>
            <th className="number">預測值</th>
            <th className="number">滿意度</th>
            <th>符合</th>
            <th className="number">平均值 95% 信賴區間</th>
            <th className="number">{batches} 個拌次平均的 95% 預測區間</th>
          </tr>
        </thead>
        <tbody>
          {solution.criteria.map((item, index) => (
            <tr key={index}>
              <td>{item.unit ? `${item.name}（${item.unit}）` : item.name}</td>
              <td>{GOALS[item.goal]}</td>
              <td className="number">
                {num(item.value)}
                {item.source === 'formula' && '（公式）'}
              </td>
              <td className="number">{num(item.desirability, 3)}</td>
              <td>{item.satisfied ? '符合' : '不符合'}</td>
              <td className="number">{interval(item.mean_interval)}</td>
              <td className="number">{interval(item.confirmation_interval)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Predict at settings that can really be batched, e.g. the solution rounded. */
function TryCard({ optimization, design }: { optimization: Optimization; design: Design }) {
  const { solution, request } = optimization
  const total = design.details.mixture?.total
  const [settings, setSettings] = useState<Record<string, string>>(() => {
    const rounded = Object.fromEntries(
      Object.entries(solution.settings).map(([name, value]) => [
        name,
        typeof value === 'number' ? String(Number(value.toPrecision(3))) : value,
      ]),
    )
    if (total !== undefined) {
      // Rounding must not change the total: the largest component makes up the difference.
      const components = design.details.mixture?.components ?? Object.keys(rounded)
      const names = [...components].sort((a, b) => Number(rounded[b]) - Number(rounded[a]))
      const others = names.slice(1).reduce((sum, name) => sum + Number(rounded[name]), 0)
      rounded[names[0]] = String(Number((total - others).toPrecision(10)))
    }
    return rounded
  })
  const [result, setResult] = useState<Solution>()
  const action = useAction()

  async function submit() {
    setResult(undefined)
    const body: Record<string, Setting> = {}
    for (const [name, value] of Object.entries(settings)) {
      const parsed = typeof solution.settings[name] === 'number' ? parseNumber(value) : value
      if (parsed === null || Number.isNaN(parsed)) throw new ApiError(`${name}必須是數值。`)
      body[name] = parsed
    }
    setResult(await post<Solution>(`optimization/${optimization.optimization_id}/evaluate`, { settings: body }))
  }

  return (
    <Card title="試算其他配比" note={`把建議值調整成實際可配料的數字，確認仍符合要求後再做確認試驗。${
        total === undefined ? '' : `${(design.details.mixture?.components ?? ['各成分']).join('、')}合計必須是 ${total}。`
      }`}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void action.run(submit)
        }}
      >
        <div className="form">
          {Object.keys(solution.settings).map((name) => {
            const levels = design.factors.find((factor) => factor.name === name)?.levels
            const change = (value: string) => setSettings({ ...settings, [name]: value })
            return (
              <Field key={name} label={withUnit(name, design.factors)}>
                {typeof solution.settings[name] === 'number' ? (
                  <input
                    required
                    inputMode="decimal"
                    value={settings[name]}
                    onChange={(event) => change(event.target.value)}
                  />
                ) : (
                  <select value={settings[name]} onChange={(event) => change(event.target.value)}>
                    {levels?.map((level) => <option key={level}>{level}</option>)}
                  </select>
                )}
              </Field>
            )
          })}
        </div>
        <div className="actions">
          <button className="primary" disabled={action.busy}>
            試算
          </button>
        </div>
      </form>
      <ErrorBox error={action.error} />
      {result && (
        <>
          <h3>
            試算結果：{Object.entries(result.settings).map(([name, value]) => `${name} ${value}`).join('、')}
          </h3>
          <p className="note">
            {result.criteria.every((item) => item.satisfied)
              ? `符合所有要求，整體滿意度 ${num(result.desirability, 3)}（建議解 ${num(solution.desirability, 3)}）。`
              : '不符合部分要求。'}
          </p>
          <CriteriaTable solution={result} batches={request.confirmation_batches} />
          {design.role !== 'viewer' && (
            <ConfirmButton
              id={optimization.optimization_id}
              label="以此配比建立確認試驗"
              settings={result.settings}
            />
          )}
        </>
      )}
    </Card>
  )
}

export function OptimizationPage({ id }: { id: string }) {
  const loaded = useLoad(id, async () => {
    const optimization = await get<Optimization>(`optimization/${id}`)
    const [design, confirmations] = await Promise.all([
      get<Design>(`designs/${optimization.design_id}`),
      getAll<ConfirmationSummary>(`confirmations?design_id=${optimization.design_id}`),
    ])
    return { optimization, design, confirmations: confirmations.filter((item) => item.optimization_id === id) }
  })
  if (!loaded.data) return <Loading error={loaded.error} />
  const { optimization, design, confirmations } = loaded.data
  const { solution, request } = optimization
  const batches = request.confirmation_batches

  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${design.project_id}`}>{design.project_id}</a> /{' '}
        <a href={`#/designs/${design.design_id}/optimize`}>{design.design_id}</a> / {id}
      </div>
      <h1>最佳化結果</h1>
      <p className="note">
        {solution.criteria.map((item) => item.name).join('、')}；計算於 {date(optimization.created_at)}
        {by(optimization.created_by)}
      </p>
      <div className="tiles">
        {Object.entries(solution.settings).map(([name, value]) => (
          <Tile
            key={name}
            label={`建議${withUnit(name, design.factors)}`}
            value={typeof value === 'number' ? num(value) : value}
          />
        ))}
        <Tile label="整體滿意度" value={num(solution.desirability, 3)} hint="0 為不可接受，1 為完全滿意" />
      </div>
      <Warnings items={optimization.warnings} />
      <Card
        title="預測結果"
        note="這是模型預測值，不是實測值。採用前請以建議配比做確認試驗，各拌次平均值應落在預測區間內。"
      >
        <CriteriaTable solution={solution} batches={batches} />
        {design.role !== 'viewer' && <ConfirmButton id={id} label="以建議配比建立確認試驗" />}
      </Card>
      <TryCard optimization={optimization} design={design} />
      {optimization.pareto.length > 1 && <ParetoCard optimization={optimization} />}
      <ConfirmationList items={confirmations} />
      {design.role !== 'viewer' && (
        <div className="actions">
          <a className="button" href={`#/designs/${design.design_id}/optimize`}>
            調整要求再計算
          </a>
        </div>
      )}
    </>
  )
}
