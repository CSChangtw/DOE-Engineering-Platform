import { useState } from 'react'
import { PasswordForm, useUser } from '../auth'

export function AccountPage() {
  const user = useUser()
  const [done, setDone] = useState(false)
  return (
    <>
      <h1>我的帳號</h1>
      <p className="note">
        {user.display_name}（{user.username}）
      </p>
      <PasswordForm onDone={() => setDone(true)} note="變更後，其他裝置上的登入都會失效。" />
      {done && (
        <div className="notice success" role="status">
          密碼已變更。
        </div>
      )}
    </>
  )
}
