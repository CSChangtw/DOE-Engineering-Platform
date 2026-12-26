import { useState } from 'react'
import { getAll, patch, post, type User } from '../api'
import { useUser } from '../auth'
import { Card, ErrorBox, Field, Loading } from '../components/ui'
import { useAction, useLoad } from '../hooks'

const EMPTY = { username: '', display_name: '', password: '', role: 'member' }

export function UsersPage() {
  const me = useUser()
  const users = useLoad('users', () => getAll<User>('users'))
  const [form, setForm] = useState(EMPTY)
  const [resetting, setResetting] = useState<{ user: User; password: string }>()
  const [message, setMessage] = useState('')
  const create = useAction()
  const change = useAction()
  const input = (key: 'username' | 'display_name' | 'password') => (
    <input
      required
      autoComplete="off"
      value={form[key]}
      onChange={(event) => setForm({ ...form, [key]: event.target.value })}
    />
  )
  const update = (user: User, body: object, done: string) =>
    change.run(async () => {
      setMessage('')
      await patch(`users/${user.user_id}`, body)
      setResetting(undefined)
      setMessage(done)
      await users.reload()
    })

  return (
    <>
      <h1>使用者管理</h1>
      <Card
        title="新增帳號"
        note="系統管理員可以管理帳號並存取所有專案。一般使用者只能看到自己參與的專案，也可以建立新專案。"
      >
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void create.run(async () => {
              await post('users', form)
              setMessage(`已建立帳號「${form.username}」，請把初始密碼交給本人。`)
              setForm(EMPTY)
              await users.reload()
            })
          }}
        >
          <div className="form">
            <Field label="帳號" hint="英文字母、數字或 . _ @ -">
              {input('username')}
            </Field>
            <Field label="顯示名稱" hint="會顯示在試驗紀錄上">
              {input('display_name')}
            </Field>
            <Field label="初始密碼" hint="至少 10 個字元，首次登入時須變更">
              {input('password')}
            </Field>
            <Field label="身分">
              <select value={form.role} onChange={(event) => setForm({ ...form, role: event.target.value })}>
                <option value="member">一般使用者</option>
                <option value="admin">系統管理員</option>
              </select>
            </Field>
          </div>
          <div className="actions">
            <button className="primary" disabled={create.busy}>
              新增帳號
            </button>
          </div>
          <ErrorBox error={create.error} />
        </form>
      </Card>
      {message && (
        <div className="notice success" role="status">
          {message}
        </div>
      )}
      <Card title="帳號列表" note="帳號只能停用，不能刪除，以保留試驗紀錄的填寫人。">
        {resetting && (
          <form
            className="notice warning"
            onSubmit={(event) => {
              event.preventDefault()
              void update(
                resetting.user,
                { password: resetting.password },
                `已重設「${resetting.user.username}」的密碼，原有登入已失效。`,
              )
            }}
          >
            <strong>重設 {resetting.user.display_name} 的密碼</strong>
            <div className="form">
              <Field label="新的初始密碼" hint="至少 10 個字元，本人登入時須變更">
                <input
                  autoFocus
                  required
                  autoComplete="off"
                  value={resetting.password}
                  onChange={(event) => setResetting({ ...resetting, password: event.target.value })}
                />
              </Field>
            </div>
            <div className="actions">
              <button className="primary" disabled={change.busy}>
                重設
              </button>
              <button type="button" onClick={() => setResetting(undefined)}>
                取消
              </button>
            </div>
          </form>
        )}
        <ErrorBox error={change.error} />
        {!users.data ? (
          <Loading error={users.error} />
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>顯示名稱</th>
                  <th>帳號</th>
                  <th>身分</th>
                  <th>狀態</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((user) => (
                  <tr key={user.user_id} className={user.active ? undefined : 'old'}>
                    <td>{user.display_name}</td>
                    <td>{user.username}</td>
                    <td>{user.role === 'admin' ? '系統管理員' : '一般使用者'}</td>
                    <td>{!user.active ? '已停用' : user.must_change_password ? '尚未變更初始密碼' : '使用中'}</td>
                    <td>
                      {user.user_id === me.user_id ? (
                        '（您自己）'
                      ) : (
                        <span className="row">
                          <button className="small" disabled={change.busy} onClick={() => setResetting({ user, password: '' })}>
                            重設密碼
                          </button>
                          <button
                            className="small"
                            disabled={change.busy}
                            onClick={() => {
                              const role = user.role === 'admin' ? 'member' : 'admin'
                              const label = role === 'admin' ? '系統管理員' : '一般使用者'
                              if (window.confirm(`確定要把 ${user.display_name} 改為${label}嗎？`))
                                void update(user, { role }, `${user.display_name} 已改為${label}。`)
                            }}
                          >
                            {user.role === 'admin' ? '改為一般使用者' : '改為管理員'}
                          </button>
                          <button
                            className="small"
                            disabled={change.busy}
                            onClick={() => {
                              const label = user.active ? '停用' : '啟用'
                              if (window.confirm(`確定要${label} ${user.display_name} 的帳號嗎？`))
                                void update(user, { active: !user.active }, `已${label} ${user.display_name} 的帳號。`)
                            }}
                          >
                            {user.active ? '停用' : '啟用'}
                          </button>
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
