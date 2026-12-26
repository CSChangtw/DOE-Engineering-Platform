import { useState } from 'react'
import { useAction } from '../hooks'
import { ErrorBox, Field } from './ui'

export function AskForm(props: { label: string; disabled?: boolean; onAsk: (message: string) => Promise<void> }) {
  const [message, setMessage] = useState('')
  const action = useAction()
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void action.run(async () => {
          await props.onAsk(message.trim())
          setMessage('')
        })
      }}
    >
      <Field label={props.label}>
        <textarea rows={4} maxLength={8000} value={message} onChange={(e) => setMessage(e.target.value)} />
      </Field>
      <div className="actions">
        <button className="primary" disabled={props.disabled || action.busy || !message.trim()}>
          送出
        </button>
      </div>
      <ErrorBox error={action.error} />
      <p className="note">
        送出後，您輸入的內容，以及此專案的因子、設計與分析結果，會傳送到外部 AI 服務（Anthropic）。平台不會自動附上人員姓名與個別試體的量測值。請勿輸入機密資料。
      </p>
    </form>
  )
}
