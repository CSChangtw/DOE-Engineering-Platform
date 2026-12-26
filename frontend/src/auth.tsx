import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, get, onSignedOut, post, remove, type User } from './api'
import { Card, ErrorBox, Field, Loading } from './components/ui'
import { useAction, useLoad } from './hooks'

const UserContext = createContext<User | null>(null)

/** The signed-in user; only used below AuthGate. */
export const useUser = () => useContext(UserContext)!

export async function signOut() {
  await remove('auth/session')
  window.location.hash = '#/'
  window.location.reload()
}

function SignInForm({ onDone, note }: { onDone: (user: User) => void; note?: string }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const action = useAction()
  const status = useLoad('status', () => get<{ setup_required: boolean }>('auth/status'))
  if (status.data?.setup_required) {
    return (
      <Card title="建立第一位管理員" note="為了安全，第一位管理員只能在執行伺服器的電腦上建立。">
        <p>請在專案資料夾執行下列指令，依提示輸入帳號與密碼，完成後重新整理此頁：</p>
        <pre>docker compose exec backend python -m app.cli create-admin</pre>
        <p className="note">沒有使用 Docker 時，請在 backend 資料夾執行 python -m app.cli create-admin。</p>
      </Card>
    )
  }
  return (
    <Card title="登入" note={note}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void action.run(async () => onDone(await post<User>('auth/session', { username, password })))
        }}
      >
        <div className="form">
          <Field label="帳號">
            <input
              autoFocus
              required
              autoComplete="username"
              autoCapitalize="none"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </Field>
          <Field label="密碼">
            <input
              required
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>
        </div>
        <div className="actions">
          <button className="primary" disabled={action.busy}>
            登入
          </button>
        </div>
        <ErrorBox error={action.error} />
        <p className="note">忘記密碼時，請聯絡系統管理員重設。</p>
      </form>
    </Card>
  )
}

export function PasswordForm({ onDone, note }: { onDone: (user: User) => void; note: string }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const action = useAction()
  const input = (value: string, set: (value: string) => void, autoComplete: string) => (
    <input
      required
      type="password"
      autoComplete={autoComplete}
      value={value}
      onChange={(event) => set(event.target.value)}
    />
  )
  return (
    <Card title="變更密碼" note={note}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void action.run(async () => {
            if (next !== again) throw new ApiError('兩次輸入的新密碼不同。')
            const user = await post<User>('auth/password', { current_password: current, new_password: next })
            setCurrent('')
            setNext('')
            setAgain('')
            onDone(user)
          })
        }}
      >
        <div className="form">
          <Field label="目前的密碼">{input(current, setCurrent, 'current-password')}</Field>
          <Field label="新密碼" hint="至少 10 個字元，不可包含帳號">
            {input(next, setNext, 'new-password')}
          </Field>
          <Field label="再輸入一次新密碼">{input(again, setAgain, 'new-password')}</Field>
        </div>
        <div className="actions">
          <button className="primary" disabled={action.busy}>
            變更密碼
          </button>
        </div>
        <ErrorBox error={action.error} />
      </form>
    </Card>
  )
}

export function AuthGate({ children, title }: { children: ReactNode; title: ReactNode }) {
  const [user, setUser] = useState<User | null>()
  const [error, setError] = useState<unknown>()
  const [expired, setExpired] = useState(false)

  useEffect(() => {
    get<User>('auth/me').then(setUser, (caught) => {
      if (caught instanceof ApiError && caught.status === 401) setUser(null)
      else setError(caught)
    })
    return onSignedOut(() => setExpired(true))
  }, [])

  const page = (content: ReactNode) => (
    <>
      <header className="top">{title}</header>
      <main className="narrow">{content}</main>
    </>
  )
  if (user === undefined) return page(<Loading error={error} />)
  if (user === null) {
    return page(
      <SignInForm
        onDone={(signedIn) => {
          setExpired(false)
          setUser(signedIn)
        }}
      />,
    )
  }
  if (user.must_change_password) {
    return page(
      <PasswordForm onDone={setUser} note="這是管理員設定的初始密碼，請先換成只有您知道的密碼。" />,
    )
  }
  return (
    <UserContext.Provider value={user}>
      {expired && (
        // Laid over the page, which stays mounted so that nothing typed in is lost.
        <div className="overlay" role="dialog" aria-label="重新登入">
          <div className="narrow">
            <SignInForm
              note="登入已過期。重新登入後可以繼續，尚未保存的內容仍在。"
              onDone={(signedIn) => {
                if (signedIn.user_id === user.user_id && !signedIn.must_change_password) setExpired(false)
                else window.location.reload()
              }}
            />
          </div>
        </div>
      )}
      {children}
    </UserContext.Provider>
  )
}
