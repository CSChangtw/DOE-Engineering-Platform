import { useState } from 'react'
import { ApiError, post, type FactorSpec } from '../api'
import { parseNumber } from '../format'
import { useAction } from '../hooks'
import { ErrorBox, Field } from './ui'

const EMPTY = { name: '', unit: '', low: '', high: '', levels: '', limit_min: '', limit_max: '' }

function number(label: string, text: string): number | null {
  const value = parseNumber(text)
  if (value !== null && !Number.isFinite(value)) throw new ApiError(`${label}必須是數值。`)
  return value
}

export function FactorForm({ projectId, onAdded }: { projectId: string; onAdded: () => void }) {
  const [type, setType] = useState<FactorSpec['type']>('continuous')
  const [values, setValues] = useState(EMPTY)
  const add = useAction()
  const input = (key: keyof typeof EMPTY, placeholder = '', numeric = false) => (
    <input
      value={values[key]}
      placeholder={placeholder}
      inputMode={numeric ? 'decimal' : undefined}
      onChange={(event) => setValues({ ...values, [key]: event.target.value })}
    />
  )

  async function submit() {
    const parts = values.levels.split(/[,，、;；]/).map((part) => part.trim()).filter(Boolean)
    const common = { name: values.name, unit: values.unit.trim() || null, type }
    const body =
      type === 'categorical'
        ? { ...common, levels: parts }
        : type === 'mixture'
          ? { ...common, low: number('最少用量', values.low), high: number('最多用量', values.high) }
          : {
            ...common,
            low: number('低水準', values.low),
            high: number('高水準', values.high),
            levels: parts.length ? parts.map((part) => number('各水準', part)) : null,
            limit_min: number('可行下限', values.limit_min),
            limit_max: number('可行上限', values.limit_max),
          }
    await post(`projects/${projectId}/factors`, body)
    setValues(EMPTY)
    onAdded()
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void add.run(submit)
      }}
    >
      <div className="form">
        <Field label="因子名稱">{input('name', '例：水膠比')}</Field>
        <Field label="類型">
          <select value={type} onChange={(event) => setType(event.target.value as typeof type)}>
            <option value="continuous">連續（數值）</option>
            <option value="categorical">類別（文字）</option>
            <option value="mixture">配方成分（合計固定）</option>
          </select>
        </Field>
        <Field label="單位（選填）">{input('unit', '例：kg/m³')}</Field>
        {type === 'continuous' ? (
          <>
            <Field label="低水準">{input('low', '0.35', true)}</Field>
            <Field label="高水準">{input('high', '0.50', true)}</Field>
            <Field label="各水準（選填）" hint="全因子或田口設計需要三個以上水準時填寫，以逗號分隔；田口設計以第一個為水準 1">
              {input('levels', '0.35, 0.40, 0.45')}
            </Field>
            <Field label="可行下限（選填）" hint="材料或施工的實際界限">
              {input('limit_min', '', true)}
            </Field>
            <Field label="可行上限（選填）">{input('limit_max', '', true)}</Field>
          </>
        ) : type === 'mixture' ? (
          <>
            <Field label="最少用量" hint="比例或重量皆可，各成分用同一單位">
              {input('low', '0.2', true)}
            </Field>
            <Field label="最多用量">{input('high', '0.6', true)}</Field>
          </>
        ) : (
          <Field label="各水準" hint="以逗號分隔">
            {input('levels', '水養, 蒸養')}
          </Field>
        )}
      </div>
      <div className="actions">
        <button className="primary" disabled={add.busy || !values.name.trim()}>
          新增因子
        </button>
      </div>
      <ErrorBox error={add.error} />
    </form>
  )
}
