import { post, type AgentAction, type AgentTask } from '../api'
import { useAction } from '../hooks'
import { ErrorBox } from './ui'

const PAGES: Record<string, string> = { DSN: 'designs', ANL: 'analysis', OPT: 'optimization', SNR: 'signals', CNF: 'confirmations' }
const DECIDED: Record<string, string> = {
  confirmed: '已確認並執行',
  rejected: '不採用',
  replaced: '已被新的提案取代',
  failed: '執行失敗',
}

function Result({ id }: { id: string }) {
  const page = PAGES[id.slice(0, 3)]
  return page ? <a href={`#/${page}/${id}`}>開啟 {id}</a> : <span>{id}</span>
}

function Proposal(props: { action: AgentAction; task: AgentTask; onChange: (task: AgentTask) => void }) {
  const { action, task } = props
  const run = useAction()
  const decide = (choice: 'confirm' | 'reject') =>
    void run.run(async () =>
      props.onChange(await post<AgentTask>(`agent/tasks/${task.task_id}/actions/${action.action_id}/${choice}`, {})),
    )
  const waiting = action.status === 'pending'
  const blocked = run.busy || task.status === 'running'
  return (
    <section className="proposal" aria-label="提案">
      <strong>{waiting ? '待您確認' : DECIDED[action.status]}</strong>
      <p>{action.summary}</p>
      {action.notes.length > 0 && (
        <ul>
          {action.notes.map((note, index) => (
            <li key={index}>{note}</li>
          ))}
        </ul>
      )}
      <details>
        <summary>完整內容</summary>
        <pre className="scroll">{JSON.stringify(action.input, null, 2)}</pre>
      </details>
      {action.result_id && <Result id={action.result_id} />}
      {waiting && task.can_continue && (
        <div className="actions">
          <button className="primary" disabled={blocked} onClick={() => decide('confirm')}>
            確認並執行
          </button>
          <button disabled={blocked} onClick={() => decide('reject')}>
            不採用
          </button>
        </div>
      )}
      <ErrorBox error={run.error} />
    </section>
  )
}

export function ActionList(props: { actions: AgentAction[]; task: AgentTask; onChange: (task: AgentTask) => void }) {
  const steps = props.actions.filter((action) => action.status === 'done' || action.status === 'error')
  const proposals = props.actions.filter((action) => !steps.includes(action))
  return (
    <>
      {steps.length > 0 && (
        <ul className="steps">
          {steps.map((step) => (
            <li key={step.action_id}>
              {step.summary}
              {step.status === 'error' && `：未成功，${step.notes.join('')}`}
            </li>
          ))}
        </ul>
      )}
      {proposals.map((action) => (
        <Proposal key={action.action_id} action={action} task={props.task} onChange={props.onChange} />
      ))}
    </>
  )
}
