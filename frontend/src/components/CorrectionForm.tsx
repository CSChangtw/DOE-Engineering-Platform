import { useState } from 'react'
import { ApiError, post } from '../api'
import { parseNumber } from '../format'
import { useAction } from '../hooks'
import { ErrorBox, Field } from './ui'

export function CorrectionForm(props: {
  title: string
  path: string
  onDone: () => Promise<void>
  onCancel: () => void
}) {
  const [value, setValue] = useState('')
  const [reason, setReason] = useState('')
  const action = useAction()
  return (
    <form
      className="notice warning"
      onSubmit={(event) => {
        event.preventDefault()
        void action.run(async () => {
          const number = parseNumber(value)
          if (number === null || !Number.isFinite(number)) throw new ApiError('更正值必須是數值。')
          await post(props.path, { value: number, reason })
          await props.onDone()
        })
      }}
    >
      <strong>{props.title}</strong>
      <div className="form">
        <Field label="更正後的值">
          <input autoFocus inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
        </Field>
        <Field label="原因" hint="原值會保留在紀錄中">
          <input value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </div>
      <div className="actions">
        <button className="primary" disabled={action.busy || !value.trim() || !reason.trim()}>
          保存更正
        </button>
        <button type="button" onClick={props.onCancel}>
          取消
        </button>
      </div>
      <ErrorBox error={action.error} />
    </form>
  )
}
