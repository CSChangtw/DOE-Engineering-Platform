import { useState } from 'react'
import {
  ApiError,
  get,
  getAll,
  post,
  type AnalysisSummary,
  type ConfirmationSummary,
  type Criterion,
  type Design,
  type FactorLimit,
  type GoalKind,
  type Optimization,
  type OptimizationSummary,
} from '../api'
import { age, by, date, GOALS, parseNumber, withUnit } from '../format'
import { go, useAction, useLoad } from '../hooks'
import type { Dataset } from '../measurements'
import { ConfirmationList } from './ConfirmationList'
import { Card, ErrorBox, Field, Loading } from './ui'

const FORMULA = 'formula'

interface Draft {
  id: number
  source: string
  name: string
  formula: string
  unit: string
  goal: GoalKind
  low: string
  high: string
  target: string
  importance: string
}

/** What the two bounds mean for each goal. */
const BOUNDS: Record<GoalKind, [string, string]> = {
  maximize: ['最低可接受', '達到即滿意'],
  minimize: ['達到即滿意', '最高可接受'],
  target: ['可接受下限', '可接受上限'],
  range: ['下限（可留空）', '上限（可留空）'],
}

const text = (value: number | null | undefined) => (value === null || value === undefined ? '' : String(value))

let nextId = 0
const blank = (source: string): Draft => ({
  id: nextId++,
  source,
  name: '',
  formula: '',
  unit: '',
  goal: source === FORMULA ? 'minimize' : 'maximize',
  low: '',
  high: '',
  target: '',
  importance: '1',
})

const fromCriterion = (item: Criterion): Draft => ({
  id: nextId++,
  source: item.analysis_id ?? FORMULA,
  name: item.name ?? '',
  formula: item.formula ?? '',
  unit: item.unit ?? '',
  goal: item.goal,
  low: text(item.low),
  high: text(item.high),
  target: text(item.target),
  importance: String(item.importance),
})

function number(label: string, value: string): number | null {
  const parsed = parseNumber(value)
  if (parsed !== null && !Number.isFinite(parsed)) throw new ApiError(`${label}必須是數值。`)
  return parsed
}

export function OptimizeTab({ design, datasets }: { design: Design; datasets: Dataset[] }) {
  const id = design.design_id
  const loaded = useLoad(id, async () => {
    const [analyses, past, confirmations] = await Promise.all([
      getAll<AnalysisSummary>(`analysis?design_id=${id}`),
      getAll<OptimizationSummary>(`optimization?design_id=${id}`),
      getAll<ConfirmationSummary>(`confirmations?design_id=${id}`),
    ])
    const last = past.at(-1)
    const previous = last && (await get<Optimization>(`optimization/${last.optimization_id}`))
    return { analyses: analyses.reverse(), past: past.reverse(), previous, confirmations: confirmations.reverse() }
  })
  if (!loaded.data) return <Loading error={loaded.error} />
  const { analyses, past, previous, confirmations } = loaded.data
  return (
    <>
      {design.role !== 'viewer' && <Card
        title="尋找最佳配比"
        note="在試驗過的範圍內，依各項目的要求找出整體最好的組合。沒有達到最低要求的組合不會被採用。"
      >
        {analyses.length === 0 ? (
          <p>
            最佳化需要分析結果。<a href={`#/designs/${id}/analysis`}>前往統計分析</a>
          </p>
        ) : (
          <OptimizeForm design={design} datasets={datasets} analyses={analyses} previous={previous} />
        )}
      </Card>}
      <Card title="最佳化紀錄">
        {past.length === 0 ? (
          <p className="note">還沒有最佳化。</p>
        ) : (
          <ul className="list">
            {past.map((item) => (
              <li key={item.optimization_id}>
                <div>
                  <a href={`#/optimization/${item.optimization_id}`}>{item.criteria.join('、')}</a>
                  <small>{date(item.created_at)}{by(item.created_by)}</small>
                </div>
                <small>{item.optimization_id}</small>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <ConfirmationList items={confirmations} />
    </>
  )
}

function OptimizeForm(props: {
  design: Design
  datasets: Dataset[]
  analyses: AnalysisSummary[]
  previous?: Optimization
}) {
  const { design, datasets, analyses, previous } = props
  const [drafts, setDrafts] = useState<Draft[]>(
    () => previous?.request.criteria.map(fromCriterion) ?? [blank(analyses[0].analysis_id)],
  )
  const [limits, setLimits] = useState<Record<string, { low: string; high: string; levels: string[] | null }>>(() =>
    Object.fromEntries(
      Object.entries(previous?.request.factor_limits ?? {}).map(([name, limit]) => [
        name,
        { low: text(limit.low), high: text(limit.high), levels: limit.levels ?? null },
      ]),
    ),
  )
  const [batches, setBatches] = useState(String(previous?.request.confirmation_batches ?? 3))
  const action = useAction()
  const continuous = design.factors.filter((factor) => factor.type !== 'categorical')

  const change = (draft: Draft, value: Partial<Draft>) =>
    setDrafts(drafts.map((old) => (old.id === draft.id ? { ...old, ...value } : old)))
  const limitOf = (name: string) => limits[name] ?? { low: '', high: '', levels: null }
  const changeLimit = (name: string, value: Partial<ReturnType<typeof limitOf>>) =>
    setLimits({ ...limits, [name]: { ...limitOf(name), ...value } })

  async function submit() {
    const criteria = drafts.map((draft): Criterion => {
      const analysis = analyses.find((item) => item.analysis_id === draft.source)
      const dataset = datasets.find(
        (item) => item.response === analysis?.response && item.age_days === analysis?.age_days,
      )
      const [low, high] = BOUNDS[draft.goal]
      return {
        name: analysis ? null : draft.name.trim(),
        analysis_id: analysis ? draft.source : null,
        formula: analysis ? null : draft.formula,
        unit: (analysis ? dataset?.unit : draft.unit.trim()) || null,
        goal: draft.goal,
        low: number(low, draft.low),
        high: number(high, draft.high),
        target: draft.goal === 'target' ? number('目標值', draft.target) : null,
        importance: draft.goal === 'range' ? 1 : Number(draft.importance),
      }
    })
    const factor_limits: Record<string, FactorLimit> = {}
    for (const { name, type } of design.factors) {
      const limit = limitOf(name)
      if (type === 'categorical') {
        if (limit.levels?.length === 0) throw new ApiError(`${name}至少要選一個水準。`)
        if (limit.levels) factor_limits[name] = { levels: limit.levels }
      } else {
        const low = number(`${name}下限`, limit.low)
        const high = number(`${name}上限`, limit.high)
        if (low !== null || high !== null) factor_limits[name] = { low, high }
      }
    }
    const result = await post<Optimization>('optimization', {
      design_id: design.design_id,
      criteria,
      factor_limits,
      confirmation_batches: Number(batches),
    })
    go(`optimization/${result.optimization_id}`)
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void action.run(submit)
      }}
    >
      {drafts.map((draft, index) => {
        const input = (key: 'name' | 'formula' | 'unit' | 'low' | 'high' | 'target', required = true) => (
          <input
            required={required}
            value={draft[key]}
            inputMode={['low', 'high', 'target'].includes(key) ? 'decimal' : undefined}
            onChange={(event) => change(draft, { [key]: event.target.value })}
          />
        )
        const [low, high] = BOUNDS[draft.goal]
        const bounded = draft.goal !== 'range'
        return (
          <fieldset className="criterion" key={draft.id} aria-label={`項目 ${index + 1}`}>
            <div className="form">
              <Field label="項目">
                <select value={draft.source} onChange={(event) => change(draft, { source: event.target.value })}>
                  {analyses.map((item) => (
                    <option key={item.analysis_id} value={item.analysis_id}>
                      {item.response}（{age(item.age_days)}）{item.analysis_id}
                    </option>
                  ))}
                  <option value={FORMULA}>自訂公式（成本、碳排等）</option>
                </select>
              </Field>
              {draft.source === FORMULA && (
                <>
                  <Field label="名稱">{input('name')}</Field>
                  <Field label="單位（選填）">{input('unit', false)}</Field>
                  <div className="wide">
                    <Field
                      label="公式"
                      hint={`可用 + - * / ** 與括號，因子名稱加中括號：${continuous.map((f) => `[${f.name}]`).join('、')}`}
                    >
                      {input('formula')}
                    </Field>
                  </div>
                </>
              )}
              <Field label="要求">
                <select
                  value={draft.goal}
                  onChange={(event) => change(draft, { goal: event.target.value as GoalKind })}
                >
                  {Object.entries(GOALS).map(([goal, label]) => (
                    <option key={goal} value={goal}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={low}>{input('low', bounded)}</Field>
              {draft.goal === 'target' && <Field label="目標值">{input('target')}</Field>}
              <Field label={high}>{input('high', bounded)}</Field>
              {bounded && (
                <Field label="重要性">
                  <select
                    value={draft.importance}
                    onChange={(event) => change(draft, { importance: event.target.value })}
                  >
                    {[1, 2, 3, 4, 5].map((value) => (
                      <option key={value} value={value}>
                        {value}
                        {value === 1 ? '（一般）' : value === 5 ? '（最重要）' : ''}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
            </div>
            {drafts.length > 1 && (
              <div className="actions">
                <button
                  type="button"
                  className="small"
                  onClick={() => setDrafts(drafts.filter((old) => old.id !== draft.id))}
                >
                  移除
                </button>
              </div>
            )}
          </fieldset>
        )
      })}
      <div className="actions">
        <button
          type="button"
          disabled={drafts.length >= 10}
          onClick={() => {
            const unused = analyses.find((item) => !drafts.some((draft) => draft.source === item.analysis_id))
            setDrafts([...drafts, blank(unused?.analysis_id ?? FORMULA)])
          }}
        >
          新增項目
        </button>
      </div>
      {design.details.constraints && (
        <p className="note">
          搜尋時會遵守因子之間的限制：{design.details.constraints.map((item) => item.label).join('；')}
          ，以及專案後來新增的限制。
        </p>
      )}
      <details open={Object.keys(limits).length > 0}>
        <summary>縮小因子範圍（選填）</summary>
        <p className="note">預設使用整個試驗範圍。留空表示不另外限制。</p>
        <div className="form">
          {design.factors.map((factor) => {
            const limit = limitOf(factor.name)
            if (factor.type !== 'categorical') {
              return (['low', 'high'] as const).map((side) => (
                <Field
                  key={factor.name + side}
                  label={`${withUnit(factor.name, design.factors)}${side === 'low' ? '下限' : '上限'}`}
                >
                  <input
                    inputMode="decimal"
                    value={limit[side]}
                    onChange={(event) => changeLimit(factor.name, { [side]: event.target.value })}
                  />
                </Field>
              ))
            }
            const levels = (factor.levels ?? []).map(String)
            const chosen = limit.levels ?? levels
            return (
              <div className="field" key={factor.name}>
                <span>{factor.name}</span>
                {levels.map((level) => (
                  <label className="check" key={level}>
                    <input
                      type="checkbox"
                      checked={chosen.includes(level)}
                      onChange={(event) =>
                        changeLimit(factor.name, {
                          levels: levels.filter((x) => (x === level ? event.target.checked : chosen.includes(x))),
                        })
                      }
                    />
                    {level}
                  </label>
                ))}
              </div>
            )
          })}
        </div>
      </details>
      <div className="form" style={{ marginTop: 12 }}>
        <Field label="確認試驗的獨立拌次數" hint="用來計算確認試驗平均值的預測區間">
          <select value={batches} onChange={(event) => setBatches(event.target.value)}>
            {Array.from({ length: 20 }, (_, i) => (
              <option key={i}>{i + 1}</option>
            ))}
          </select>
        </Field>
      </div>
      <div className="actions">
        <button className="primary" disabled={action.busy}>
          {action.busy ? '計算中…' : '尋找最佳配比'}
        </button>
      </div>
      <ErrorBox error={action.error} />
    </form>
  )
}
