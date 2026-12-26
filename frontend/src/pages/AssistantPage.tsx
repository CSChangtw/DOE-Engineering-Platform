import { get, getAll, post, type AgentStatus, type AgentTask, type AgentTaskSummary, type Project } from '../api'
import { useUser } from '../auth'
import { AskForm } from '../components/AskForm'
import { Card, Loading } from '../components/ui'
import { by, date } from '../format'
import { go, useLoad } from '../hooks'

const EXAMPLES = [
  '想研究水膠比、爐石粉取代率與強塑劑對 28 天抗壓強度的影響，最多做 20 盤，請幫我規劃。',
  '最新的分析可信嗎？哪個因子影響最大？',
  '依目前的分析，強度至少 42 MPa、坍度 16 至 22 公分，請找出較好的配比。',
]

export function AssistantPage({ id }: { id: string }) {
  const user = useUser()
  const { data, error } = useLoad(id, async () => {
    const [project, status, tasks] = await Promise.all([
      get<Project>(`projects/${id}`),
      get<AgentStatus>('agent/status'),
      getAll<AgentTaskSummary>(`agent/tasks?project_id=${id}`),
    ])
    return { project, status, tasks }
  })
  if (!data) return <Loading error={error} />
  const { project, status, tasks } = data
  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${id}`}>{project.name}</a> / AI 助理
      </div>
      <h1>AI 助理</h1>
      {!status.configured && (
        <div className="notice warning">
          AI 助理尚未啟用。
          {user.role === 'admin'
            ? '請依 documentation/AGENT.md 在伺服器設定 AI 服務的金鑰與模型。'
            : '請聯絡系統管理員。'}
          其他功能不受影響。
        </div>
      )}
      {status.configured && project.role === 'viewer' && (
        <div className="notice warning">檢視者可以閱讀對話，但不能發問。</div>
      )}
      {status.configured && project.role !== 'viewer' && (
        <Card
          title="開始新的對話"
          note="AI 助理會協助規劃試驗、選擇方法、解讀分析與尋找配比。所有數值由平台計算；任何新增或執行都要經您確認。"
        >
          <AskForm
            label="想做什麼研究，或想了解什麼？"
            onAsk={async (message) => {
              const task = await post<AgentTask>('agent/tasks', { project_id: id, message })
              go(`assistant/${task.task_id}`)
            }}
          />
          <h3>可以這樣問</h3>
          <ul>
            {EXAMPLES.map((example) => (
              <li key={example}>{example}</li>
            ))}
          </ul>
          {user.role === 'admin' && (
            <p className="note">
              本月已使用約 {status.tokens_this_month.toLocaleString()} 個 token，上限 {status.monthly_limit.toLocaleString()}。
            </p>
          )}
        </Card>
      )}
      <p className="note">
        AI 助理依 <a href="#/skills">Skill</a> 中的作業規範進行。
      </p>
      <Card title="對話紀錄">
        {tasks.length === 0 ? (
          <p className="note">還沒有對話。</p>
        ) : (
          <ul className="list">
            {tasks.map((task) => (
              <li key={task.task_id}>
                <div>
                  <a href={`#/assistant/${task.task_id}`}>{task.title}</a>
                  <small>
                    {date(task.created_at)}
                    {by(task.created_by)}
                    {task.pending > 0 && `；${task.pending} 個提案待確認`}
                  </small>
                </div>
                <small>{task.task_id}</small>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  )
}
