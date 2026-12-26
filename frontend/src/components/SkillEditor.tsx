import { useState } from 'react'
import { post, put, type SkillVersion } from '../api'
import { useAction } from '../hooks'
import { Card, ErrorBox, Field } from './ui'

/** Write a new draft based on `from`, or go on with it if it is a draft already. */
export function SkillEditor(props: {
  skill: string
  from: SkillVersion
  onSaved: (version: SkillVersion) => void
  onCancel: () => void
}) {
  const { from } = props
  const editing = from.status === 'draft'
  const [form, setForm] = useState({
    description: from.description,
    text: from.text,
    change: 'patch',
    note: editing ? from.note : '',
  })
  const action = useAction()
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [key]: event.target.value })
  return (
    <Card
      title={editing ? `修改草稿 ${from.version}` : `以 ${from.version} 為基礎建立新版本`}
      note="儲存後是草稿，AI 還不會使用；檢查通過並發布後才生效。內容會傳送到外部 AI 服務，請勿寫入機密資料。"
    >
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void action.run(async () => {
            const path = `skills/${props.skill}/versions`
            props.onSaved(
              editing
                ? await put<SkillVersion>(`${path}/${from.version_id}`, form)
                : await post<SkillVersion>(path, form),
            )
          })
        }}
      >
        <Field label="說明" hint="AI 依此判斷什麼時候要用，請寫明適用情況">
          <input required maxLength={300} value={form.description} onChange={set('description')} />
        </Field>
        <Field label="內容">
          <textarea required className="code" rows={24} value={form.text} onChange={set('text')} />
        </Field>
        <div className="form">
          <Field label="修改幅度" hint="決定新的版本號">
            <select value={form.change} onChange={set('change')}>
              <option value="patch">修正文字</option>
              <option value="minor">增加內容</option>
              <option value="major">改變流程</option>
            </select>
          </Field>
          <Field label="修改原因">
            <input maxLength={500} value={form.note} onChange={set('note')} />
          </Field>
        </div>
        <div className="actions">
          <button className="primary" disabled={action.busy}>
            儲存草稿
          </button>
          <button type="button" onClick={props.onCancel}>
            取消
          </button>
        </div>
        <ErrorBox error={action.error} />
      </form>
    </Card>
  )
}
