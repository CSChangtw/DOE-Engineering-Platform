import { useState } from 'react'
import { get, patch, post, remove, type SkillDetail, type SkillVersion, type SkillVersionSummary } from '../api'
import { useUser } from '../auth'
import { Answer } from '../components/Answer'
import { SkillEditor } from '../components/SkillEditor'
import { Card, ErrorBox, Loading } from '../components/ui'
import { by, date, ORIGINS, SKILL_CATEGORIES } from '../format'
import { useAction, useLoad } from '../hooks'

const state = (version: SkillVersionSummary) =>
  version.current ? '使用中' : { draft: '草稿', published: '可改用', archived: '已封存' }[version.status]

function Changes({ lines }: { lines: string[] }) {
  if (lines.length === 0) return <p className="note">內容與使用中的版本相同。</p>
  return (
    <pre className="diff scroll">
      {lines.map((line, index) => (
        <span key={index} className={line[0] === '+' ? 'added' : line[0] === '-' ? 'removed' : undefined}>
          {line.startsWith('@@') ? '…' : line}
          {'\n'}
        </span>
      ))}
    </pre>
  )
}

export function SkillPage({ id }: { id: string }) {
  const admin = useUser().role === 'admin'
  const [chosen, setChosen] = useState<string>()
  const [editing, setEditing] = useState(false)
  const [message, setMessage] = useState('')
  const action = useAction()
  const { data, error, reload } = useLoad(`${id}/${chosen ?? ''}`, async () => {
    const skill = await get<SkillDetail>(`skills/${id}`)
    const key = chosen ?? skill.versions.find((version) => version.current)!.version_id
    return { skill, shown: await get<SkillVersion>(`skills/${id}/versions/${key}`) }
  })
  if (!data) return <Loading error={error} />
  const { skill, shown } = data
  const path = `skills/${id}/versions/${shown.version_id}`
  const change = (done: string, work: () => Promise<unknown>, gone = false) =>
    void action.run(async () => {
      setMessage('')
      await work()
      setMessage(done)
      // Stay on this version, or go back to the current one if it no longer exists.
      const next = gone ? undefined : shown.version_id
      if (next === chosen) await reload()
      else setChosen(next)
    })

  return (
    <>
      <div className="crumbs">
        <a href="#/skills">AI Skill</a> / {id}
      </div>
      <h1>{skill.name}</h1>
      <p className="note">
        {SKILL_CATEGORIES[skill.category] ?? skill.category}；使用版本 {skill.version}（{ORIGINS[skill.origin]}）；
        {skill.enabled ? '啟用' : '已停用'}
        {skill.engine !== 'none' && `；計算模組 ${skill.engine}`}
      </p>
      {skill.newer && (
        <div className="notice warning">平台附帶較新的版本 {skill.newer}。目前使用的是管理員選擇的版本，可在下方比較後改用。</div>
      )}
      {admin && (
        <div className="actions">
          <button
            disabled={action.busy}
            onClick={() => {
              const label = skill.enabled ? '停用' : '啟用'
              const effect = skill.enabled ? 'AI 會立即不再使用它。' : '新的對話會開始使用它。'
              if (window.confirm(`確定要${label} ${skill.name} 嗎？${effect}`))
                change(`已${label}。`, () => patch(`skills/${id}`, { enabled: !skill.enabled }))
            }}
          >
            {skill.enabled ? '停用此 Skill' : '啟用此 Skill'}
          </button>
        </div>
      )}
      {message && (
        <div className="notice success" role="status">
          {message}
        </div>
      )}
      <ErrorBox error={action.error} />

      <Card title="版本" note="每段對話從開始到結束都使用同一個版本；改用其他版本只影響之後的新對話。">
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>版本</th>
                <th>來源</th>
                <th>狀態</th>
                <th>建立</th>
                <th>修改原因</th>
              </tr>
            </thead>
            <tbody>
              {skill.versions.map((version) => (
                <tr key={version.version_id} className={version.status === 'archived' ? 'old' : undefined}>
                  <td>
                    <button
                      className="small"
                      aria-pressed={version.version_id === shown.version_id}
                      onClick={() => {
                        setEditing(false)
                        setMessage('')
                        setChosen(version.version_id)
                      }}
                    >
                      {version.version}
                    </button>
                  </td>
                  <td>{ORIGINS[version.origin]}</td>
                  <td>{state(version)}</td>
                  <td>
                    {date(version.created_at)}
                    {by(version.created_by)}
                  </td>
                  <td>{version.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {editing ? (
        <SkillEditor
          key={shown.version_id}
          skill={id}
          from={shown}
          onCancel={() => setEditing(false)}
          onSaved={(version) => {
            setEditing(false)
            setMessage(`已儲存草稿 ${version.version}。`)
            if (version.version_id === chosen) void reload()
            else setChosen(version.version_id)
          }}
        />
      ) : (
        <Card title={`版本 ${shown.version}（${ORIGINS[shown.origin]}，${state(shown)}）`} note={shown.description}>
          {admin && shown.problems.length > 0 && (
            <div className="notice error">
              <strong>沒有通過檢查，不能發布</strong>
              <ul>
                {shown.problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </div>
          )}
          {admin && (
            <div className="actions">
              {!shown.current && (
                <button
                  className="primary"
                  disabled={action.busy || shown.problems.length > 0}
                  onClick={() => {
                    if (window.confirm(`確定要讓新的對話使用版本 ${shown.version} 嗎？`))
                      change(`新的對話會使用版本 ${shown.version}。`, () => post(`${path}/publish`, {}))
                  }}
                >
                  {shown.status === 'draft' ? '發布' : '改用此版本'}
                </button>
              )}
              <button disabled={action.busy} onClick={() => setEditing(true)}>
                {shown.status === 'draft' ? '修改草稿' : '以此建立新版本'}
              </button>
              {shown.status === 'published' && !shown.current && (
                <button disabled={action.busy} onClick={() => change('已封存。', () => post(`${path}/archive`, {}))}>
                  封存
                </button>
              )}
              {shown.status === 'draft' && (
                <button
                  disabled={action.busy}
                  onClick={() => {
                    if (window.confirm(`確定要刪除草稿 ${shown.version} 嗎？`))
                      change('已刪除草稿。', () => remove(path), true)
                  }}
                >
                  刪除草稿
                </button>
              )}
            </div>
          )}
          {!shown.current && (
            <details open={shown.status === 'draft'}>
              <summary>與使用中版本 {skill.version} 的差異</summary>
              <Changes lines={shown.diff} />
            </details>
          )}
          <Answer text={shown.text} />
        </Card>
      )}
    </>
  )
}
