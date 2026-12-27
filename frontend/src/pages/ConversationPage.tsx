import { useEffect, useState } from 'react'
import { get, post, type AgentTask } from '../api'
import { ActionList } from '../components/ActionList'
import { Answer } from '../components/Answer'
import { AskForm } from '../components/AskForm'
import { Card, ErrorBox, Loading } from '../components/ui'
import { by, date } from '../format'
import { useAction, useLoad } from '../hooks'

const WAIT = 1500

export function ConversationPage({ id }: { id: string }) {
  const { data, error } = useLoad(id, () => get<AgentTask>(`agent/tasks/${id}`))
  // What the server said after the page was loaded.
  const [newer, setNewer] = useState<AgentTask>()
  const [lost, setLost] = useState<unknown>()
  const retry = useAction()
  const task = newer ?? data
  const running = task?.status === 'running'

  useEffect(() => {
    if (!running) return
    // Keep asking after a failed request: the connection may come back.
    let active = true
    let timer: ReturnType<typeof setTimeout>
    const wait = () => {
      timer = setTimeout(async () => {
        try {
          const latest = await get<AgentTask>(`agent/tasks/${id}`)
          if (!active) return
          setNewer(latest)
          setLost(undefined)
        } catch (caught) {
          if (!active) return
          setLost(caught)
        }
        wait()
      }, WAIT)
    }
    wait()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [running, id])

  if (!task) return <Loading error={error} />
  const send = async (message: string | null) =>
    setNewer(await post<AgentTask>(`agent/tasks/${id}/messages`, message === null ? {} : { message }))
  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${task.project_id}`}>{task.project_id}</a> /{' '}
        <a href={`#/projects/${task.project_id}/assistant`}>AI 助理</a> / {task.task_id}
      </div>
      <h1>{task.title}</h1>
      <p className="note">
        {date(task.created_at)}
        {by(task.created_by)}。文字說明由 AI 產生，可能有誤；採用前請對照平台上的計算結果。
      </p>
      <div className="conversation">
        {task.entries.map((entry, index) =>
          entry.source === 'user' ? (
            <p key={index} className="question">
              {entry.text}
            </p>
          ) : (
            <div key={index}>
              {entry.text && <Answer text={entry.text} />}
              <ActionList actions={entry.actions} task={task} onChange={setNewer} />
            </div>
          ),
        )}
        {running && (
          <p className="note" role="status">
            AI 助理處理中…可以離開此頁，稍後再回來看。
          </p>
        )}
      </div>
      <ErrorBox error={lost} />
      {task.status === 'failed' && (
        <div className="notice error" role="alert">
          <strong>{task.error}</strong>
          {task.can_continue && (
            <div className="actions">
              <button disabled={retry.busy} onClick={() => void retry.run(() => send(null))}>
                重試
              </button>
            </div>
          )}
          <ErrorBox error={retry.error} />
        </div>
      )}
      {task.can_continue ? (
        <Card title="繼續對話">
          <AskForm label="訊息" disabled={running} onAsk={send} />
        </Card>
      ) : (
        <p className="note">只有開始這段對話的人可以繼續發問與確認提案。</p>
      )}
    </>
  )
}
