import { useState } from 'react'
import {
  fileUrl,
  getAll,
  post,
  type AnalysisSummary,
  type ConfirmationSummary,
  type Design,
  type OptimizationSummary,
  type Report,
  type SignalSummary,
} from '../api'
import { age, by, CONFIRMATION_STATUS, date, SIGNAL_GOALS } from '../format'
import { useAction, useLoad } from '../hooks'
import { Card, ErrorBox, Field, Loading } from './ui'

interface Records {
  analyses: AnalysisSummary[]
  signals: SignalSummary[]
  optimizations: OptimizationSummary[]
  confirmations: ConfirmationSummary[]
}

const FORMATS = { docx: 'Word', pdf: 'PDF', html: 'HTML' }

export function ReportTab({ design }: { design: Design }) {
  const id = design.design_id
  const loaded = useLoad(id, async () => {
    const [analyses, signals, optimizations, confirmations, reports] = await Promise.all([
      getAll<AnalysisSummary>(`analysis?design_id=${id}`),
      getAll<SignalSummary>(`signal-to-noise?design_id=${id}`),
      getAll<OptimizationSummary>(`optimization?design_id=${id}`),
      getAll<ConfirmationSummary>(`confirmations?design_id=${id}`),
      getAll<Report>(`reports?design_id=${id}`),
    ])
    return { analyses, signals, optimizations, confirmations, reports: reports.reverse() }
  })
  if (!loaded.data) return <Loading error={loaded.error} />
  const { reports } = loaded.data
  return (
    <>
      {design.role !== 'viewer' && <ReportForm designId={id} records={loaded.data} reload={loaded.reload} />}
      <Card title="報告紀錄" note="報告產生後內容固定，不會隨日後的更正改變；數據有更動時請重新產生。">
        {reports.length === 0 ? (
          <p className="note">還沒有報告。</p>
        ) : (
          <ul className="list">
            {reports.map((report) => (
              <li key={report.report_id}>
                <div>
                  {report.title}
                  <small>
                    {report.report_id}；{date(report.created_at)}
                    {by(report.created_by)}
                  </small>
                </div>
                <span className="row">
                  {report.files.map((file) => (
                    <a
                      key={file.format}
                      className="button small"
                      href={fileUrl(`reports/${report.report_id}/files/${file.format}`)}
                      download
                      aria-label={`下載 ${report.report_id} ${FORMATS[file.format]}`}
                    >
                      {FORMATS[file.format]}
                    </a>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  )
}

/** The newest analysis of each response, the newest optimization and its confirmations. */
function defaults({ analyses, signals, optimizations, confirmations }: Records): Set<string> {
  const newest = new Map(analyses.map((item) => [`${item.response}\n${item.age_days}`, item.analysis_id]))
  const signal = new Map(signals.map((item) => [`${item.response}\n${item.age_days}`, item.signal_id]))
  const last = optimizations.at(-1)?.optimization_id
  return new Set([
    ...newest.values(),
    ...signal.values(),
    ...(last ? [last] : []),
    ...confirmations.filter((item) => item.optimization_id === last).map((item) => item.confirmation_id),
  ])
}

function ReportForm(props: { designId: string; records: Records; reload: () => Promise<void> }) {
  const { designId, records, reload } = props
  const [chosen, setChosen] = useState(() => defaults(records))
  const [title, setTitle] = useState('')
  const [organization, setOrganization] = useState('')
  const [notes, setNotes] = useState('')
  const [done, setDone] = useState('')
  const action = useAction()

  const groups = [
    {
      label: '統計分析',
      items: records.analyses.map((item) => ({
        id: item.analysis_id,
        text: `${item.response}（${age(item.age_days)}）`,
        at: item.created_at,
      })),
    },
    {
      label: 'S/N 比分析',
      items: records.signals.map((item) => ({
        id: item.signal_id,
        text: `${item.response}（${age(item.age_days)}）${SIGNAL_GOALS[item.goal]}`,
        at: item.created_at,
      })),
    },
    {
      label: '最佳化',
      items: records.optimizations.map((item) => ({
        id: item.optimization_id,
        text: item.criteria.join('、'),
        at: item.created_at,
      })),
    },
    {
      label: '確認試驗',
      items: records.confirmations.map((item) => ({
        id: item.confirmation_id,
        text: CONFIRMATION_STATUS[item.status],
        at: item.created_at,
      })),
    },
  ]
  const [analysis_ids, signal_ids, optimization_ids, confirmation_ids] = groups.map((group) =>
    group.items.map((item) => item.id).filter((id) => chosen.has(id)),
  )
  const toggle = (id: string, on: boolean) => {
    const next = new Set(chosen)
    if (on) next.add(id)
    else next.delete(id)
    setChosen(next)
  }

  return (
    <Card
      title="產生報告"
      note="同時產生 Word、PDF 與 HTML，內容包含設計、實測數據、統計分析、最佳化、確認試驗、更正紀錄與版本追溯。HTML 版可離線用瀏覽器開啟，反應曲面可以旋轉。"
    >
      <form
        onSubmit={(event) => {
          event.preventDefault()
          setDone('')
          void action.run(async () => {
            const report = await post<Report>('reports', {
              design_id: designId,
              title: title.trim() || null,
              organization: organization.trim() || null,
              notes: notes.trim() || null,
              analysis_ids,
              signal_ids,
              optimization_ids,
              confirmation_ids,
            })
            setDone(report.report_id)
            await reload()
          })
        }}
      >
        <div className="form">
          <Field label="報告標題（選填）" hint="留空時使用專案名稱">
            <input maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} />
          </Field>
          <Field label="單位（選填）">
            <input maxLength={200} value={organization} onChange={(event) => setOrganization(event.target.value)} />
          </Field>
          <div className="wide">
            <Field label="備註（選填）">
              <textarea rows={2} maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} />
            </Field>
          </div>
        </div>
        {groups.map(
          (group) =>
            group.items.length > 0 && (
              <fieldset className="criterion" key={group.label}>
                <legend>{group.label}</legend>
                {[...group.items].reverse().map((item) => (
                  <label className="check" key={item.id}>
                    <input
                      type="checkbox"
                      checked={chosen.has(item.id)}
                      onChange={(event) => toggle(item.id, event.target.checked)}
                    />
                    <span>
                      {item.text} <small className="note">{item.id}；{date(item.at)}</small>
                    </span>
                  </label>
                ))}
              </fieldset>
            ),
        )}
        {records.analyses.length === 0 && (
          <p className="note">還沒有統計分析，報告只會包含設計與實測數據。</p>
        )}
        <p className="note">
          沒有勾選的紀錄會在報告中註明「未納入」。最佳化與確認試驗所依據的分析會自動納入。
        </p>
        <div className="actions">
          <button className="primary" disabled={action.busy}>
            {action.busy ? '產生中…' : '產生報告'}
          </button>
        </div>
        <ErrorBox error={action.error} />
        {done && (
          <div className="notice success" role="status">
            已產生 {done}，可在下方下載。
          </div>
        )}
      </form>
    </Card>
  )
}
