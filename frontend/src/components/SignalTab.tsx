import { useState } from 'react'
import { getAll, post, type Design, type SignalAnalysis, type SignalGoal, type SignalSummary } from '../api'
import { age, by, date, SIGNAL_GOALS } from '../format'
import { go, useAction, useLoad } from '../hooks'
import type { Dataset } from '../measurements'
import { Card, ErrorBox, Field, Loading } from './ui'

export const SIGNAL_METHODS = ['D00', 'D01', 'D02', 'D03']

/** Taguchi's signal-to-noise analysis: start one, or open an earlier one. */
export function SignalTab({ design, datasets }: { design: Design; datasets: Dataset[] }) {
  const id = design.design_id
  const past = useLoad(id, () => getAll<SignalSummary>(`signal-to-noise?design_id=${id}`))
  const [key, setKey] = useState(datasets[0]?.key)
  const [goal, setGoal] = useState<SignalGoal>('larger')
  const action = useAction()
  const dataset = datasets.find((item) => item.key === key)
  if (!dataset) return null
  return (
    <Card
      title="S/N 比分析（田口法）"
      note="比較各因子水準的平均表現與穩定性，找出影響較大的因子與較佳水準。每個組合有重複拌次時，結果才反映拌次之間的變異。"
    >
      {design.role !== 'viewer' && (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void action.run(async () => {
              const { response, age_days } = dataset
              const made = await post<SignalAnalysis>('signal-to-noise', { design_id: id, response, age_days, goal })
              go(`signals/${made.signal_id}`)
            })
          }}
        >
          <div className="form">
            <Field label="分析的量測項目">
              <select value={key} onChange={(event) => setKey(event.target.value)}>
                {datasets.map((item) => (
                  <option key={item.key} value={item.key}>
                    {item.response}（{age(item.age_days)}）
                  </option>
                ))}
              </select>
            </Field>
            <Field label="品質特性">
              <select value={goal} onChange={(event) => setGoal(event.target.value as SignalGoal)}>
                {Object.entries(SIGNAL_GOALS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <div className="actions">
            <button className="primary" disabled={action.busy}>
              計算 S/N 比
            </button>
          </div>
          <ErrorBox error={action.error} />
        </form>
      )}
      {!past.data ? (
        <Loading error={past.error} />
      ) : (
        past.data.length > 0 && (
          <ul className="list">
            {[...past.data].reverse().map((item) => (
              <li key={item.signal_id}>
                <div>
                  <a href={`#/signals/${item.signal_id}`}>
                    {item.response}（{age(item.age_days)}）{SIGNAL_GOALS[item.goal]}
                  </a>
                  <small>
                    {date(item.created_at)}
                    {by(item.created_by)}
                  </small>
                </div>
                <small>{item.signal_id}</small>
              </li>
            ))}
          </ul>
        )
      )}
    </Card>
  )
}
