import { useState } from 'react'
import { get, getAll, post, type Analysis, type AnalysisSummary, type Design, type Mix } from '../api'
import { age, by, date } from '../format'
import { go, useAction, useLoad } from '../hooks'
import { latestOnly, type Dataset } from '../measurements'
import { InteractionPicker } from './InteractionPicker'
import { Card, ErrorBox, Field, Loading } from './ui'

export function AnalysisTab({ design, datasets }: { design: Design; datasets: Dataset[] }) {
  const id = design.design_id
  const past = useLoad(id, () => getAll<AnalysisSummary>(`analysis?design_id=${id}`))
  const mixes = useLoad(id, () => get<Mix[]>(`mixes?design_id=${id}`))
  const [useActual, setUseActual] = useState(true)
  const [key, setKey] = useState(datasets[0]?.key)
  // Two-level factors cannot support squared terms, so start such designs with a linear model.
  // Center points alone show that there is curvature, but not which factor causes it.
  const curved = design.design_matrix.some(
    (run) => run.point_type !== 'center' && Object.values(run.coded).some((x) => Math.abs(x) !== 1),
  )
  const mixture = design.details.mixture !== undefined
  // With other factors, interactions are a choice again: all of them or none.
  const combined = design.details.mixture?.components !== undefined
  const scheffe = mixture && !combined
  // A cubic term needs four settings of a continuous factor.
  const cubic = design.factors.some(
    ({ name, type }) =>
      type === 'continuous' && new Set(design.design_matrix.map((run) => run.actual[name])).size >= 4,
  )
  const suggested = design.details.suggested_model
  const [type, setType] = useState(
    mixture ? design.details.model! : (suggested?.type ?? (curved ? 'quadratic' : 'linear')),
  )
  // Designs that cannot separate every interaction start with main effects only.
  const confounded = design.method_id === 'D03' || (design.details.resolution ?? 5) < 5
  const [interactions, setInteractions] = useState<'all' | 'none' | 'chosen'>(
    design.details.alias_chains && confounded
      ? 'chosen'
      : confounded || suggested?.include_interactions === false
        ? 'none'
        : 'all',
  )
  const [pairs, setPairs] = useState<[string, string][]>([])
  const [exclude, setExclude] = useState<{ response_id: string; reason: string }[]>([])
  const action = useAction()
  const dataset = datasets.find((item) => item.key === key)

  async function analyse() {
    const analysis = await post<Analysis>('analysis', {
      design_id: id,
      response: dataset!.response,
      age_days: dataset!.age_days,
      model: {
        type,
        include_interactions: scheffe || interactions !== 'none',
        interactions: !mixture && interactions === 'chosen' ? pairs : null,
      },
      use_actual_settings: useActual,
      exclude,
    })
    go(`analysis/${analysis.analysis_id}`)
  }

  const choices = dataset ? dataset.rows.filter(latestOnly(dataset)) : []
  return (
    <>
      {design.role !== 'viewer' && <Card title="執行分析" note={
        mixture
          ? `使用 Scheffé 配方模型${combined ? '加上其他因子' : ''}，以拌次平均值為分析單位。`
          : '以拌次平均值為分析單位，同拌次的試體不算獨立重複。'
      }>
        {!dataset ? (
          <p>
            還沒有試驗數據。<a href={`#/designs/${id}/data`}>前往輸入數據</a>
          </p>
        ) : (
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void action.run(analyse)
            }}
          >
            <div className="form">
              <Field label="量測項目">
                <select
                  value={key}
                  onChange={(event) => {
                    setKey(event.target.value)
                    setExclude([])
                  }}
                >
                  {datasets.map((item) => (
                    <option key={item.key} value={item.key}>
                      {item.response}（{age(item.age_days)}）
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="模型">
                <select value={type} onChange={(event) => setType(event.target.value)}>
                  <option value="quadratic">二次（可描述曲率）</option>
                  <option value="linear">一次</option>
                  {!mixture && cubic && <option value="cubic">三次（連續因子各加三次項）</option>}
                  {mixture && <option value="special_cubic">特殊三次（加入三成分混合項）</option>}
                </select>
              </Field>
              {!scheffe && (
                <Field label={combined ? '交互作用（含配方與其他因子）' : '二因子交互作用'}>
                  <select
                    value={interactions}
                    onChange={(event) => setInteractions(event.target.value as typeof interactions)}
                  >
                    <option value="all">全部納入</option>
                    {!combined && <option value="chosen">自行選擇</option>}
                    <option value="none">不納入</option>
                  </select>
                </Field>
              )}
            </div>
            {!mixture && interactions === 'chosen' && (
              <InteractionPicker design={design} value={pairs} onChange={setPairs} />
            )}
            {(mixes.data?.length ?? 0) > 0 && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={useActual}
                  onChange={(event) => setUseActual(event.target.checked)}
                />
                使用實際配比（已登錄 {mixes.data!.length} 個拌次，其餘使用設計值）
              </label>
            )}
            <details>
              <summary>排除數據</summary>
              <p className="note">只排除有具體原因的數據，例如試體破損。原因會隨分析保存。</p>
              {exclude.map((item, index) => {
                const change = (value: Partial<typeof item>) =>
                  setExclude(exclude.map((old, i) => (i === index ? { ...old, ...value } : old)))
                return (
                  <div className="form" key={index}>
                    <Field label="數據">
                      <select
                        value={item.response_id}
                        onChange={(event) => change({ response_id: event.target.value })}
                      >
                        {choices.map((row) => (
                          <option key={row.response_id} value={row.response_id}>
                            試驗 {row.run_order}／{row.batch}／{row.specimen}：{row.value}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="原因">
                      <input
                        required
                        value={item.reason}
                        onChange={(event) => change({ reason: event.target.value })}
                      />
                    </Field>
                    <div className="actions">
                      <button
                        type="button"
                        onClick={() => setExclude(exclude.filter((_, i) => i !== index))}
                      >
                        移除
                      </button>
                    </div>
                  </div>
                )
              })}
              <button
                type="button"
                className="small"
                onClick={() => setExclude([...exclude, { response_id: choices[0].response_id, reason: '' }])}
              >
                新增一筆
              </button>
            </details>
            <div className="actions">
              <button className="primary" disabled={action.busy}>
                執行分析
              </button>
            </div>
            <ErrorBox error={action.error} />
          </form>
        )}
      </Card>}
      <Card title="分析紀錄">
        {!past.data ? (
          <Loading error={past.error} />
        ) : past.data.length === 0 ? (
          <p className="note">還沒有分析。</p>
        ) : (
          <ul className="list">
            {[...past.data].reverse().map((item) => (
              <li key={item.analysis_id}>
                <div>
                  <a href={`#/analysis/${item.analysis_id}`}>
                    {item.response}（{age(item.age_days)}）
                  </a>
                  <small>{date(item.created_at)}{by(item.created_by)}</small>
                </div>
                <small>{item.analysis_id}</small>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  )
}
