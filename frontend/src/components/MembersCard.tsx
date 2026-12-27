import { useState } from 'react'
import { get, put, remove, type Member, type ProjectRole } from '../api'
import { useUser } from '../auth'
import { ROLES } from '../format'
import { go, useAction, useLoad } from '../hooks'
import { AuditTable } from './AuditTable'
import { Card, ErrorBox, Field, Loading } from './ui'

const PROJECT_ROLES: ProjectRole[] = ['viewer', 'editor', 'owner']

export function MembersCard(props: { projectId: string; role: ProjectRole; reload: () => Promise<void> }) {
  const { projectId, role, reload } = props
  const me = useUser()
  const path = `projects/${projectId}/members`
  const members = useLoad(path, () => get<Member[]>(path))
  const [username, setUsername] = useState('')
  const [newRole, setNewRole] = useState<ProjectRole>('editor')
  const action = useAction()
  const manage = role === 'owner'

  const set = (name: string, value: ProjectRole) =>
    action.run(async () => {
      await put(path, { username: name, role: value })
      setUsername('')
      await members.reload()
      // Changing one's own role changes what the rest of the page offers.
      if (name.trim().toLowerCase() === me.username.toLowerCase()) await reload()
    })
  const drop = (member: Member) =>
    action.run(async () => {
      await remove(`${path}/${member.user_id}`)
      if (member.user_id === me.user_id && me.role !== 'admin') go('')
      else await members.reload()
    })

  return (
    <Card title="專案成員" note="檢視者只能查看；編輯者可以新增設計、數據與分析；負責人還可以管理成員。">
      {!members.data ? (
        <Loading error={members.error} />
      ) : (
        <ul className="list">
          {members.data.map((member) => (
            <li key={member.user_id}>
              <div>
                {member.display_name}
                <small>
                  {member.username}
                  {!member.active && '（已停用）'}
                </small>
              </div>
              {manage ? (
                <span className="row">
                  <select
                    className="small"
                    aria-label={`${member.display_name}的角色`}
                    disabled={action.busy}
                    value={member.role}
                    onChange={(event) => void set(member.username, event.target.value as ProjectRole)}
                  >
                    {PROJECT_ROLES.map((item) => (
                      <option key={item} value={item}>
                        {ROLES[item]}
                      </option>
                    ))}
                  </select>
                  <button
                    className="small"
                    disabled={action.busy}
                    onClick={() =>
                      window.confirm(`確定要將 ${member.display_name} 移出專案嗎？`) && void drop(member)
                    }
                  >
                    移除
                  </button>
                </span>
              ) : (
                <small>{ROLES[member.role]}</small>
              )}
            </li>
          ))}
        </ul>
      )}
      {manage && (
        <>
          <h3>加入成員</h3>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void set(username, newRole)
            }}
          >
            <div className="form">
              <Field label="成員帳號" hint="帳號由系統管理員建立">
                <input
                  required
                  autoComplete="off"
                  autoCapitalize="none"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                />
              </Field>
              <Field label="角色">
                <select value={newRole} onChange={(event) => setNewRole(event.target.value as ProjectRole)}>
                  {PROJECT_ROLES.map((item) => (
                    <option key={item} value={item}>
                      {ROLES[item]}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="actions">
              <button disabled={action.busy || !username.trim()}>加入</button>
            </div>
          </form>
        </>
      )}
      <ErrorBox error={action.error} />
      {manage && <AuditDetails projectId={projectId} />}
    </Card>
  )
}

/** Loaded only when opened. */
function AuditDetails({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false)
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>操作紀錄</summary>
      {open && <AuditTable path={`projects/${projectId}/audit`} />}
    </details>
  )
}
