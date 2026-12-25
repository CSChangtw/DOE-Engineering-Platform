import { useEffect, useMemo, useState } from 'react'
import { ApiError, post, upload, type DataRow, type Design, type Measurement } from '../api'
import { age, date, num, parseNumber, withUnit } from '../format'
import { useAction } from '../hooks'
import { latestOnly, type Dataset } from '../measurements'
import { Card, ErrorBox, Field } from './ui'

interface Entry {
  run_order: number
  batch: string
  specimen: string
  value: string
}

interface Draft {
  response: string
  unit: string
  age: string
  entries: Entry[]
}

const EMPTY: Draft = { response: '', unit: '', age: '28', entries: [] }
const EDIT_LIMIT = 300

function readDraft(key: string): Draft {
  try {
    return { ...EMPTY, ...JSON.parse(localStorage.getItem(key) ?? '{}') }
  } catch {
    return EMPTY
  }
}

/** The draft survives reloads and lost connections until it is imported or cleared. */
function useDraft(designId: string) {
  const key = `doe-draft-${designId}`
  const [draft, setDraft] = useState(() => readDraft(key))
  useEffect(() => {
    try {
      if (draft === EMPTY) localStorage.removeItem(key)
      else localStorage.setItem(key, JSON.stringify(draft))
    } catch {
      // Storage full or disabled: entry still works, only without the safety copy.
    }
  }, [key, draft])
  return [draft, setDraft] as const
}

function EntryCard({ design, reload }: { design: Design; reload: () => Promise<void> }) {
  const [draft, setDraft] = useDraft(design.design_id)
  const [batches, setBatches] = useState('1')
  const [specimens, setSpecimens] = useState('3')
  const [message, setMessage] = useState('')
  const action = useAction()
  const runs = useMemo(
    () => new Map(design.design_matrix.map((run) => [run.run_order, run])),
    [design],
  )
  const names = design.factors.map((factor) => factor.name)
  const filled = draft.entries.filter((entry) => entry.value.trim())
  const edit = (change: Partial<Draft>) => {
    setDraft({ ...draft, ...change })
    setMessage('')
  }
  const replaceAllowed = () =>
    filled.length === 0 || window.confirm(`目前填寫的 ${filled.length} 筆數據會被取代，要繼續嗎？`)

  function openTable() {
    if (!replaceAllowed()) return
    const entries: Entry[] = []
    for (const run of design.design_matrix)
      for (let b = 1; b <= Number(batches); b++)
        for (let s = 1; s <= Number(specimens); s++)
          entries.push({ run_order: run.run_order, batch: `B${b}`, specimen: `S${s}`, value: '' })
    edit({ entries })
  }

  async function readFile(file: File) {
    if (!replaceAllowed()) return
    const path = `designs/${design.design_id}/worksheet/read`
    const { rows, blank_rows } = await upload<{ rows: DataRow[]; blank_rows: number }>(path, file)
    edit({ entries: rows.map((row) => ({ ...row, value: String(row.value) })) })
    setMessage(
      `已讀取 ${rows.length} 筆` + (blank_rows ? `，略過 ${blank_rows} 列空白` : '') + '，尚未保存。',
    )
  }

  async function submit() {
    const days = parseNumber(draft.age)
    if (days === null || !(days >= 0)) throw new ApiError('齡期必須是 0 以上的數值。')
    const rows = filled.map(({ value, ...entry }) => {
      const number = parseNumber(value)!
      if (!Number.isFinite(number))
        throw new ApiError(`試驗順序 ${entry.run_order} 的量測值「${value}」不是數值。`)
      return { ...entry, value: number }
    })
    await post('responses/import', {
      design_id: design.design_id,
      response: draft.response,
      unit: draft.unit.trim() || null,
      age_days: days,
      rows,
    })
    setDraft(EMPTY)
    setMessage(`已保存 ${rows.length} 筆數據。`)
    await reload()
  }

  const count = [1, 2, 3, 4, 5, 6]
  const form = `/api/v1/designs/${design.design_id}/worksheet?batches=${batches}&specimens=${specimens}`
  return (
    <Card
      title="輸入數據"
      note="拌次是獨立的一次拌和；同一盤混凝土做的多個試體，請填同一個拌次、不同試體。"
    >
      <div className="form">
        <Field label="每個組合的拌次數">
          <select value={batches} onChange={(e) => setBatches(e.target.value)}>
            {count.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </Field>
        <Field label="每拌次的試體數">
          <select value={specimens} onChange={(e) => setSpecimens(e.target.value)}>
            {count.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </Field>
      </div>
      <div className="actions">
        <button onClick={openTable}>在網頁填寫</button>
        <a className="button" href={form} download>
          下載 Excel 表單
        </a>
        <label className="button">
          上傳填好的 Excel
          <input
            type="file"
            accept=".xlsx"
            hidden
            onChange={(event) => {
              const file = event.target.files?.[0]
              event.target.value = '' // allow choosing the same file again
              if (file) void action.run(() => readFile(file))
            }}
          />
        </label>
      </div>
      {draft.entries.length > 0 && (
        <>
          <h3>數據說明</h3>
          <div className="form">
            <Field label="量測項目">
              <input
                value={draft.response}
                placeholder="例：抗壓強度"
                onChange={(e) => edit({ response: e.target.value })}
              />
            </Field>
            <Field label="單位（選填）">
              <input
                value={draft.unit}
                placeholder="例：MPa"
                onChange={(e) => edit({ unit: e.target.value })}
              />
            </Field>
            <Field label="齡期（天）" hint="坍度等新拌性質填 0">
              <input
                inputMode="decimal"
                value={draft.age}
                onChange={(e) => edit({ age: e.target.value })}
              />
            </Field>
          </div>
          <h3>量測值</h3>
          {draft.entries.length > EDIT_LIMIT && (
            <p className="note">
              資料較多，只顯示前 {EDIT_LIMIT} 列；保存時會包含全部 {filled.length} 筆。
            </p>
          )}
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th className="number">試驗順序</th>
                  {names.map((name) => (
                    <th key={name} className="number">
                      {withUnit(name, design.factors)}
                    </th>
                  ))}
                  <th>拌次</th>
                  <th>試體</th>
                  <th>量測值</th>
                </tr>
              </thead>
              <tbody>
                {draft.entries.slice(0, EDIT_LIMIT).map((entry, index) => (
                  <tr key={index}>
                    <td className="number">{entry.run_order}</td>
                    {names.map((name) => {
                      const value = runs.get(entry.run_order)?.actual[name]
                      return (
                        <td key={name} className="number">
                          {typeof value === 'number' ? num(value, 6) : value}
                        </td>
                      )
                    })}
                    <td>{entry.batch}</td>
                    <td>{entry.specimen}</td>
                    <td>
                      <input
                        inputMode="decimal"
                        aria-label={`試驗 ${entry.run_order} 拌次 ${entry.batch} 試體 ${entry.specimen}`}
                        value={entry.value}
                        onChange={(event) =>
                          edit({
                            entries: draft.entries.map((item, i) =>
                              i === index ? { ...item, value: event.target.value } : item,
                            ),
                          })
                        }
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="actions">
            <button
              className="primary"
              disabled={action.busy || filled.length === 0 || !draft.response.trim()}
              onClick={() => void action.run(submit)}
            >
              保存 {filled.length} 筆數據
            </button>
            <button disabled={action.busy} onClick={() => replaceAllowed() && setDraft(EMPTY)}>
              清除
            </button>
            {!draft.response.trim() && <span className="note">請先填寫量測項目。</span>}
          </div>
        </>
      )}
      {message && (
        <div className="notice success" role="status">
          {message}
        </div>
      )}
      <ErrorBox error={action.error} />
    </Card>
  )
}

function CorrectionForm(props: { row: Measurement; onDone: () => Promise<void>; onCancel: () => void }) {
  const [value, setValue] = useState('')
  const [reason, setReason] = useState('')
  const action = useAction()
  const { row } = props
  return (
    <form
      className="notice warning"
      onSubmit={(event) => {
        event.preventDefault()
        void action.run(async () => {
          const number = parseNumber(value)
          if (number === null || !Number.isFinite(number)) throw new ApiError('更正值必須是數值。')
          await post(`responses/${row.response_id}/corrections`, { value: number, reason })
          await props.onDone()
        })
      }}
    >
      <strong>
        更正試驗順序 {row.run_order}、拌次 {row.batch}、試體 {row.specimen}（原值 {row.value}）
      </strong>
      <div className="form">
        <Field label="更正後的值">
          <input autoFocus inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
        </Field>
        <Field label="原因" hint="原值會保留在紀錄中">
          <input value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </div>
      <div className="actions">
        <button className="primary" disabled={action.busy || !value.trim() || !reason.trim()}>
          保存更正
        </button>
        <button type="button" onClick={props.onCancel}>
          取消
        </button>
      </div>
      <ErrorBox error={action.error} />
    </form>
  )
}

function DatasetCard(props: { design: Design; dataset: Dataset; reload: () => Promise<void> }) {
  const { design, dataset, reload } = props
  const [correcting, setCorrecting] = useState<Measurement>()
  const latest = useMemo(() => latestOnly(dataset), [dataset])
  const current = dataset.rows.filter(latest)
  const measured = new Set(current.map((row) => row.run_order)).size
  const shown = dataset.rows.slice(0, 500)
  return (
    <Card
      title={`${dataset.response}（${age(dataset.age_days)}${dataset.unit ? `，${dataset.unit}` : ''}）`}
      note={`實測值 ${current.length} 筆；已完成 ${measured}／${design.design_size} 個試驗組合。`}
    >
      {correcting && (
        <CorrectionForm
          key={correcting.response_id}
          row={correcting}
          onCancel={() => setCorrecting(undefined)}
          onDone={async () => {
            await reload()
            setCorrecting(undefined)
          }}
        />
      )}
      <details>
        <summary>查看與更正數據</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th className="number">試驗順序</th>
                <th>拌次</th>
                <th>試體</th>
                <th className="number">實測值</th>
                <th>紀錄時間</th>
                <th>狀態</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.response_id} className={latest(row) ? undefined : 'old'}>
                  <td className="number">{row.run_order}</td>
                  <td>{row.batch}</td>
                  <td>{row.specimen}</td>
                  <td className="number">{row.value}</td>
                  <td>{date(row.created_at)}</td>
                  <td>
                    {latest(row) ? (
                      <button className="small" onClick={() => setCorrecting(row)}>
                        更正
                      </button>
                    ) : (
                      '已被更正'
                    )}
                    {row.correction_reason && ` 更正原因：${row.correction_reason}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {dataset.rows.length > shown.length && <p className="note">只顯示前 {shown.length} 列。</p>}
      </details>
    </Card>
  )
}

export function DataTab(props: { design: Design; datasets: Dataset[]; reload: () => Promise<void> }) {
  return (
    <>
      <EntryCard design={props.design} reload={props.reload} />
      {props.datasets.map((dataset) => (
        <DatasetCard key={dataset.key} {...props} dataset={dataset} />
      ))}
    </>
  )
}
