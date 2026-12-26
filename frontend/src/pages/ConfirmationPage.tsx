import { useState } from 'react'
import {
  ApiError,
  get,
  post,
  type Confirmation,
  type ConfirmationValue,
  type CriterionCheck,
  type Design,
} from '../api'
import { CorrectionForm } from '../components/CorrectionForm'
import { MixGrid } from '../components/MixGrid'
import { Card, ErrorBox, Field, Loading, Tile, Warnings } from '../components/ui'
import { by, CONFIRMATION_STATUS, date, GOALS, interval, num, parseNumber, withUnit } from '../format'
import { useAction, useLoad } from '../hooks'

const title = (check: CriterionCheck) => (check.unit ? `${check.name}（${check.unit}）` : check.name)
const yes = (value: boolean | null, good: string, bad: string) => (value === null ? '—' : value ? good : bad)

function Verdict({ confirmation }: { confirmation: Confirmation }) {
  const { status, checks, planned_batches } = confirmation
  if (status === 'pending') {
    const done = Math.min(
      ...checks.filter((check) => check.source === 'model').map((check) => check.batches.length),
    )
    return (
      <div className="notice warning">
        <strong>數據尚未齊全</strong>：每個量測項目需要 {planned_batches} 個獨立拌次，目前最少的項目有 {done} 個。
      </div>
    )
  }
  if (status === 'confirmed') {
    return (
      <div className="notice success">
        <strong>確認通過</strong>：實測平均都落在預測區間內，且符合所有要求。
      </div>
    )
  }
  const outside = checks.filter((check) => check.inside === false).map((check) => check.name)
  const unmet = checks.filter((check) => check.meets_goal === false).map((check) => check.name)
  return (
    <div className="notice error">
      <strong>確認未通過</strong>
      <ul>
        {outside.length > 0 && (
          <li>
            {outside.join('、')}的實測平均不在預測區間內，模型在此配比可能不準。請先查核試驗紀錄，再考慮補做試驗並重新分析。
          </li>
        )}
        {unmet.length > 0 && <li>{unmet.join('、')}不符合要求，不建議採用此配比。</li>}
      </ul>
    </div>
  )
}

function CheckTable({ confirmation }: { confirmation: Confirmation }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>項目</th>
            <th>要求</th>
            <th className="number">預測值</th>
            <th className="number">95% 預測區間</th>
            <th className="number">實測平均</th>
            <th>落點</th>
            <th>符合要求</th>
            <th>各拌次實測平均</th>
          </tr>
        </thead>
        <tbody>
          {confirmation.checks.map((check, index) => (
            <tr key={index}>
              <td>{title(check)}</td>
              <td>{GOALS[check.goal]}</td>
              <td className="number">
                {num(check.predicted)}
                {check.source === 'formula' && check.predicted !== null && '（公式）'}
              </td>
              <td className="number">{interval(check.interval)}</td>
              <td className="number">{num(check.measured)}</td>
              <td>{yes(check.inside, '區間內', '區間外')}</td>
              <td>{yes(check.meets_goal, '符合', '不符合')}</td>
              <td>{check.batches.map((row) => `${row.batch}：${num(row.mean)}`).join('、') || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const COUNTS = Array.from({ length: 20 }, (_, i) => i + 1)

function EntryCard(props: { confirmation: Confirmation; labels: Map<string, string>; reload: () => Promise<void> }) {
  const { confirmation, labels, reload } = props
  const [analysis, setAnalysis] = useState([...labels.keys()][0])
  const [batches, setBatches] = useState(confirmation.planned_batches)
  const [specimens, setSpecimens] = useState(3)
  const [typed, setTyped] = useState<Record<string, string>>({})
  const [message, setMessage] = useState('')
  const action = useAction()
  const existing = new Set(
    confirmation.values.filter((row) => row.analysis_id === analysis).map((row) => `${row.batch}/${row.specimen}`),
  )
  const rows = COUNTS.slice(0, batches)
    .flatMap((b) => COUNTS.slice(0, specimens).map((s) => ({ batch: `B${b}`, specimen: `S${s}` })))
    .filter((row) => !existing.has(`${row.batch}/${row.specimen}`))
  const text = (row: { batch: string; specimen: string }) => typed[`${row.batch}/${row.specimen}`] ?? ''
  const filled = rows.filter((row) => text(row).trim())

  async function submit() {
    const values = filled.map((row) => {
      const value = parseNumber(text(row))!
      if (!Number.isFinite(value)) throw new ApiError(`拌次 ${row.batch}、試體 ${row.specimen} 的量測值不是數值。`)
      return { ...row, value }
    })
    await post(`confirmations/${confirmation.confirmation_id}/values`, { analysis_id: analysis, rows: values })
    setTyped({})
    setMessage(`已保存 ${values.length} 筆${labels.get(analysis)}數據。`)
    await reload()
  }

  return (
    <Card title="輸入確認試驗數據" note="每個拌次都要重新拌和。同一盤做的多個試體，請填同一個拌次、不同試體。">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void action.run(submit)
        }}
      >
        <div className="form">
          <Field label="量測項目">
            <select
              value={analysis}
              onChange={(event) => {
                setAnalysis(event.target.value)
                setTyped({})
                setMessage('')
              }}
            >
              {[...labels].map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="拌次數">
            <select value={batches} onChange={(event) => setBatches(Number(event.target.value))}>
              {COUNTS.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </Field>
          <Field label="每拌次的試體數">
            <select value={specimens} onChange={(event) => setSpecimens(Number(event.target.value))}>
              {COUNTS.slice(0, 6).map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </Field>
        </div>
        {rows.length === 0 ? (
          <p className="note">此項目的數據已全部輸入；需要更多拌次時請增加拌次數。</p>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>拌次</th>
                  <th>試體</th>
                  <th>量測值</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.batch}/${row.specimen}`}>
                    <td>{row.batch}</td>
                    <td>{row.specimen}</td>
                    <td>
                      <input
                        inputMode="decimal"
                        aria-label={`拌次 ${row.batch} 試體 ${row.specimen}`}
                        value={text(row)}
                        onChange={(event) => {
                          setTyped({ ...typed, [`${row.batch}/${row.specimen}`]: event.target.value })
                          setMessage('')
                        }}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="actions">
          <button className="primary" disabled={action.busy || filled.length === 0}>
            保存 {filled.length} 筆數據
          </button>
        </div>
      </form>
      {message && (
        <div className="notice success" role="status">
          {message}
        </div>
      )}
      <ErrorBox error={action.error} />
    </Card>
  )
}

function HistoryCard(props: {
  confirmation: Confirmation
  labels: Map<string, string>
  canEdit: boolean
  reload: () => Promise<void>
}) {
  const { confirmation, labels, canEdit, reload } = props
  const [correcting, setCorrecting] = useState<ConfirmationValue>()
  const replaced = confirmation.mixes.filter((mix) => mix.superseded || mix.correction_reason)
  if (confirmation.values.length === 0 && replaced.length === 0) return null
  return (
    <Card title="原始紀錄">
      {correcting && (
        <CorrectionForm
          key={correcting.value_id}
          title={`更正${labels.get(correcting.analysis_id)}、拌次 ${correcting.batch}、試體 ${correcting.specimen}（原值 ${correcting.value}）`}
          path={`confirmations/values/${correcting.value_id}/corrections`}
          onCancel={() => setCorrecting(undefined)}
          onDone={async () => {
            await reload()
            setCorrecting(undefined)
          }}
        />
      )}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>項目</th>
              <th>拌次</th>
              <th>試體</th>
              <th className="number">實測值</th>
              <th>紀錄時間</th>
              <th>填寫人</th>
              <th>狀態</th>
            </tr>
          </thead>
          <tbody>
            {confirmation.values.map((row) => (
              <tr key={row.value_id} className={row.superseded ? 'old' : undefined}>
                <td>{labels.get(row.analysis_id)}</td>
                <td>{row.batch}</td>
                <td>{row.specimen}</td>
                <td className="number">{row.value}</td>
                <td>{date(row.created_at)}</td>
                <td>{row.created_by ?? '—'}</td>
                <td>
                  {row.superseded
                    ? '已被更正'
                    : canEdit && (
                        <button className="small" onClick={() => setCorrecting(row)}>
                          更正
                        </button>
                      )}
                  {row.correction_reason && ` 更正原因：${row.correction_reason}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {replaced.length > 0 && (
        <>
          <h3>實際配比的更正</h3>
          <ul>
            {replaced.map((mix, index) => (
              <li key={index}>
                拌次 {mix.batch}：{Object.entries(mix.actual).map(([name, value]) => `${name} ${value}`).join('、')}
                （{date(mix.created_at)}
                {mix.correction_reason && `，更正原因：${mix.correction_reason}`}
                {mix.superseded && '，已被更正'}）
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  )
}

export function ConfirmationPage({ id }: { id: string }) {
  const loaded = useLoad(id, async () => {
    const confirmation = await get<Confirmation>(`confirmations/${id}`)
    return { confirmation, design: await get<Design>(`designs/${confirmation.design_id}`) }
  })
  if (!loaded.data) return <Loading error={loaded.error} />
  const { confirmation, design } = loaded.data
  const { settings, checks } = confirmation
  const canEdit = design.role !== 'viewer'
  const labels = new Map(
    checks.flatMap((check) => (check.analysis_id ? [[check.analysis_id, title(check)] as const] : [])),
  )
  const current = new Map(confirmation.mixes.filter((mix) => !mix.superseded).map((mix) => [mix.batch, mix.actual]))
  const batches = new Set([
    ...COUNTS.slice(0, confirmation.planned_batches).map((n) => `B${n}`),
    ...confirmation.values.map((row) => row.batch),
    ...current.keys(),
  ])

  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${design.project_id}`}>{design.project_id}</a> /{' '}
        <a href={`#/designs/${design.design_id}/optimize`}>{design.design_id}</a> /{' '}
        <a href={`#/optimization/${confirmation.optimization_id}`}>{confirmation.optimization_id}</a> / {id}
      </div>
      <h1>確認試驗</h1>
      <p className="note">
        {CONFIRMATION_STATUS[confirmation.status]}；預定 {confirmation.planned_batches} 個獨立拌次；建立於{' '}
        {date(confirmation.created_at)}
        {by(confirmation.created_by)}
      </p>
      <div className="tiles">
        {Object.entries(settings).map(([name, value]) => (
          <Tile
            key={name}
            label={`預定${withUnit(name, design.factors)}`}
            value={typeof value === 'number' ? num(value) : value}
          />
        ))}
      </div>
      <Verdict confirmation={confirmation} />
      <Warnings items={confirmation.warnings} />
      <Card
        title="預測與實測比較"
        note="預測值依各拌次的實際配比計算；預測區間依實際完成的拌次數計算，會隨數據增加而更新。"
      >
        <CheckTable confirmation={confirmation} />
        <details>
          <summary>試驗前的預測</summary>
          <p className="note">建立確認試驗時保存，不會隨實測結果改變。</p>
          <ul>
            {confirmation.planned.criteria.map((item, index) => (
              <li key={index}>
                {item.name}：{num(item.value)}
                {item.confirmation_interval && `，95% 預測區間 ${interval(item.confirmation_interval)}`}
              </li>
            ))}
          </ul>
        </details>
      </Card>
      {design.factors.some((factor) => factor.type !== 'categorical') && (
        <Card title="實際配比" note="秤料後的實際值與預定不同時請登錄；空白表示與淺色數字相同。">
          <MixGrid
            factors={design.factors}
            readOnly={!canEdit}
            targets={[...batches].map((batch) => ({
              key: batch,
              label: batch,
              planned: settings,
              current: current.get(batch),
            }))}
            onSave={async (rows, reason) => {
              await post(`confirmations/${id}/mixes`, {
                reason,
                rows: rows.map(({ target, actual }) => ({ batch: target.key, actual })),
              })
              await loaded.reload()
            }}
          />
        </Card>
      )}
      {canEdit && <EntryCard confirmation={confirmation} labels={labels} reload={loaded.reload} />}
      <HistoryCard canEdit={canEdit} confirmation={confirmation} labels={labels} reload={loaded.reload} />
    </>
  )
}
