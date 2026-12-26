import { useState } from 'react'
import { get, type AuditEntry } from '../api'
import { date, ROLES } from '../format'
import { useAction, useLoad } from '../hooks'
import { ErrorBox, Loading } from './ui'

const PAGE = 50

const OPERATIONS: Record<string, string> = {
  create: '新增',
  update: '修改',
  delete: '刪除',
  login: '登入',
  logout: '登出',
  login_failed: '登入失敗',
  agent_confirm: '確認 AI 提案',
  skill_publish: '發布',
  skill_archive: '封存',
  skill_enable: '啟用',
  skill_disable: '停用',
}

const OBJECTS: Record<string, string> = {
  projects: '專案',
  factors: '因子',
  factor_constraints: '因子限制',
  designs: '實驗設計',
  experiments: '試驗紀錄',
  responses: '試驗數據',
  batch_mixes: '實際配比',
  analyses: '分析',
  signal_analyses: 'S/N 比分析',
  optimization_results: '最佳化',
  confirmations: '確認試驗',
  confirmation_mixes: '確認試驗的實際配比',
  confirmation_values: '確認試驗數據',
  reports: '報告',
  agent_tasks: 'AI 對話',
  skill_versions: 'Skill 版本',
  project_members: '專案成員',
  users: '帳號',
}

const FIELDS: Record<string, string> = {
  user: '對象',
  username: '帳號',
  display_name: '顯示名稱',
  name: '名稱',
  role: '角色',
  active: '啟用',
  password_hash: '密碼',
  must_change_password: '須變更密碼',
}

const show = (value: unknown) =>
  typeof value === 'boolean' ? (value ? '是' : '否') : (ROLES[String(value)] ?? String(value))

function target(entry: AuditEntry): string {
  if (!entry.object_type) return ''
  const name = OBJECTS[entry.object_type] ?? entry.object_type
  if (entry.count > 1) return `${name} ${entry.count} 筆${entry.first ? `（${entry.first} 至 ${entry.last}）` : ''}`
  return entry.first ? `${name} ${entry.first}` : name
}

export function AuditTable({ path }: { path: string }) {
  const first = useLoad(path, () => get<AuditEntry[]>(`${path}?limit=${PAGE}`))
  const [older, setOlder] = useState<AuditEntry[]>([])
  const [ended, setEnded] = useState(false)
  const more = useAction()
  if (!first.data) return <Loading error={first.error} />
  const entries = [...first.data, ...older]
  return (
    <>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>時間</th>
              <th>使用者</th>
              <th>操作</th>
              <th>對象</th>
              <th>內容</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry, index) => (
              <tr key={index}>
                <td>{date(entry.created_at)}</td>
                <td>{entry.user ?? (entry.operation === 'login_failed' ? '未知帳號' : '伺服器命令列')}</td>
                <td>{OPERATIONS[entry.operation] ?? entry.operation}</td>
                <td>{target(entry)}</td>
                <td>
                  {Object.entries(entry.details)
                    .map(([key, value]) => `${FIELDS[key] ?? key}：${show(value)}`)
                    .join('；')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {first.data.length === PAGE && !ended && (
        <div className="actions">
          <button
            disabled={more.busy}
            onClick={() =>
              void more.run(async () => {
                const page = await get<AuditEntry[]>(`${path}?limit=${PAGE}&offset=${entries.length}`)
                setOlder([...older, ...page])
                setEnded(page.length < PAGE)
              })
            }
          >
            載入更早的紀錄
          </button>
        </div>
      )}
      <ErrorBox error={more.error} />
    </>
  )
}
