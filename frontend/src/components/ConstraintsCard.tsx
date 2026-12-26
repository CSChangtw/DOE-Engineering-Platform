import { useState } from 'react'
import { ApiError, post, remove, type Constraint, type ConstraintSpec, type Factor } from '../api'
import { constraintLabel } from '../constraints'
import { parseNumber, withUnit } from '../format'
import { useAction } from '../hooks'
import { Card, ErrorBox, Field } from './ui'

interface Props {
  projectId: string
  factors: Factor[]
  constraints: Constraint[]
  canEdit: boolean
  reload: () => Promise<void>
}

/** What was typed so far, or null while it is not a complete limit. */
function read(names: string[], values: Record<string, string>, low: string, high: string): ConstraintSpec | null {
  const terms: Record<string, number> = {}
  for (const name of names) {
    const value = parseNumber(values[name] ?? '')
    if (value !== null && !Number.isFinite(value)) return null
    if (value) terms[name] = value
  }
  const spec = { terms, low: parseNumber(low), high: parseNumber(high) }
  const bounds = [spec.low, spec.high].filter((bound) => bound !== null)
  return Object.keys(terms).length >= 2 && bounds.length > 0 && bounds.every(Number.isFinite) ? spec : null
}

function ConstraintForm({ projectId, factors, reload }: Omit<Props, 'constraints' | 'canEdit'>) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [low, setLow] = useState('')
  const [high, setHigh] = useState('')
  const add = useAction()
  const spec = read(factors.map((factor) => factor.name), values, low, high)

  async function submit() {
    if (!spec) throw new ApiError('請填至少兩個因子的倍數，以及下限或上限；都必須是數值。')
    await post(`projects/${projectId}/constraints`, spec)
    setValues({})
    setLow('')
    setHigh('')
    await reload()
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void add.run(submit)
      }}
    >
      <p className="note">
        限制合計時，相關因子的倍數都填 1。限制「甲不超過乙的 2 倍」時，甲填 1、乙填 -2、上限填 0。
      </p>
      <div className="form">
        {factors.map((factor) => (
          <Field key={factor.factor_id} label={`${withUnit(factor.name, factors)}的倍數`}>
            <input
              inputMode="decimal"
              placeholder="留白表示不列入"
              value={values[factor.name] ?? ''}
              onChange={(event) => setValues({ ...values, [factor.name]: event.target.value })}
            />
          </Field>
        ))}
        <Field label="限制下限（選填）">
          <input inputMode="decimal" value={low} onChange={(event) => setLow(event.target.value)} />
        </Field>
        <Field label="限制上限（選填）">
          <input inputMode="decimal" value={high} onChange={(event) => setHigh(event.target.value)} />
        </Field>
      </div>
      {spec && <p>限制內容：{constraintLabel(spec)}</p>}
      <div className="actions">
        <button className="primary" disabled={add.busy}>
          新增限制
        </button>
      </div>
      <ErrorBox error={add.error} />
    </form>
  )
}

export function ConstraintsCard({ projectId, factors, constraints, canEdit, reload }: Props) {
  const action = useAction()
  const numeric = factors.filter((factor) => factor.type !== 'categorical')
  if (constraints.length === 0 && (!canEdit || numeric.length < 2)) return null
  return (
    <Card
      title="因子之間的限制"
      note="排除做不出來的組合，例如兩種摻料合計的上限。之後產生的設計與最佳化都會遵守；已建立的設計不變。"
    >
      {constraints.length > 0 && (
        <ul className="list">
          {constraints.map((item) => (
            <li key={item.constraint_id}>
              <div>
                <strong>{item.label}</strong>
                {item.missing_factors.length > 0 && (
                  <small>
                    因子{item.missing_factors.join('、')}已刪除，這個限制暫時無法檢查；重新新增同名因子後會恢復。
                  </small>
                )}
              </div>
              {canEdit && (
                <button
                  className="small"
                  disabled={action.busy}
                  onClick={() => {
                    if (!window.confirm(`確定要刪除限制「${item.label}」嗎？`)) return
                    void action.run(async () => {
                      await remove(`projects/${projectId}/constraints/${item.constraint_id}`)
                      await reload()
                    })
                  }}
                >
                  刪除
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <ErrorBox error={action.error} />
      {canEdit && numeric.length >= 2 && (
        <details>
          <summary>新增限制</summary>
          <ConstraintForm projectId={projectId} factors={numeric} reload={reload} />
        </details>
      )}
    </Card>
  )
}
