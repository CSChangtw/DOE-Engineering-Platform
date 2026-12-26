import { useState } from 'react'
import { ApiError, post, type Factor, type RecommendationResult, type Recommendation } from '../api'
import { METHOD_NAMES, num, parseNumber } from '../format'
import { useAction } from '../hooks'
import { ErrorBox, Field } from './ui'

const PURPOSES = {
  prediction: '建立預測模型',
  optimization: '找最佳配比或條件',
  screening: '篩選重要因子',
  comparison: '比較各水準的差異',
  exploration: '初步探索，還不清楚趨勢',
  robustness: '讓品質更穩定（S/N 比）',
}
const SHOWN = 3

interface Props {
  projectId: string
  factors: Omit<Factor, 'factor_id'>[]
  busy: boolean
  onUse: (choice: Recommendation) => void
}

function Choice({ item, rank, busy, onUse }: { item: Recommendation; rank: number } & Pick<Props, 'busy' | 'onUse'>) {
  return (
    <li className="choice">
      <div className="choice-head">
        <strong>
          {rank}. {METHOD_NAMES[item.method_id]}
        </strong>
        <span>
          {item.design_size} 次試驗；推薦分數 {num(item.score, 3)}
        </span>
        <button type="button" disabled={busy} onClick={() => onUse(item)}>
          採用並預覽
        </button>
      </div>
      <p>{item.reason.join('')}</p>
      {item.limitations.length > 0 && <p className="note">限制：{item.limitations.join('')}</p>}
      <details>
        <summary>評分依據</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>項目</th>
                <th className="number">權重</th>
                <th className="number">得分</th>
                <th>依據</th>
              </tr>
            </thead>
            <tbody>
              {item.criteria.map((row) => (
                <tr key={row.name}>
                  <td>{row.name}</td>
                  <td className="number">{row.weight * 100}%</td>
                  <td className="number">{num(row.score, 3)}</td>
                  <td>{row.basis}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </li>
  )
}

/** Suggests methods for the selected factors. Lives inside the design form, so no form of its own. */
export function MethodAdvisor({ projectId, factors, busy, onUse }: Props) {
  const [form, setForm] = useState({
    purpose: 'prediction',
    maxRuns: '',
    regionKnown: true,
    avoidExtremes: false,
    total: '1',
  })
  const [result, setResult] = useState<RecommendationResult>()
  const action = useAction()
  const mixture = factors.some((factor) => factor.type === 'mixture')
  const update = (change: Partial<typeof form>) => {
    setForm({ ...form, ...change })
    setResult(undefined)
  }

  async function ask() {
    setResult(undefined)
    const body: Record<string, unknown> = {
      project_id: projectId,
      purpose: form.purpose,
      factors,
      region_known: form.regionKnown,
      avoid_extremes: form.avoidExtremes,
    }
    if (form.maxRuns.trim()) {
      const runs = parseNumber(form.maxRuns)
      if (runs === null || !Number.isInteger(runs) || runs < 1 || runs > 200) {
        throw new ApiError('最多試驗次數必須是 1 到 200 的整數。')
      }
      body.max_runs = runs
    }
    if (mixture) {
      const total = parseNumber(form.total)
      if (total === null || !(total > 0)) throw new ApiError('配方總量必須是正數。')
      body.mixture_total = total
    }
    setResult(await post<RecommendationResult>('doe/recommend', body))
  }

  const choices = (items: Recommendation[], first: number) => (
    <ol className="choices">
      {items.map((item, index) => (
        <Choice key={item.method_id} item={item} rank={first + index} busy={busy} onUse={onUse} />
      ))}
    </ol>
  )
  return (
    <details className="advisor">
      <summary>不確定選哪一種？依研究目的推薦</summary>
      <div className="form">
        <Field label="研究目的">
          <select value={form.purpose} onChange={(e) => update({ purpose: e.target.value })}>
            {Object.entries(PURPOSES).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="最多試驗次數（選填）" hint="能做的獨立拌次總數，留白時以 200 為上限">
          <input inputMode="numeric" value={form.maxRuns} onChange={(e) => update({ maxRuns: e.target.value })} />
        </Field>
        {mixture && (
          <Field label="配方用量合計">
            <input inputMode="decimal" value={form.total} onChange={(e) => update({ total: e.target.value })} />
          </Field>
        )}
      </div>
      {form.purpose === 'optimization' && !mixture && (
        <label className="check">
          <input
            type="checkbox"
            checked={!form.regionKnown}
            onChange={(e) => update({ regionKnown: !e.target.checked })}
          />
          還不知道最佳範圍大概在哪裡
        </label>
      )}
      {!mixture && (
        <label className="check">
          <input
            type="checkbox"
            checked={form.avoidExtremes}
            onChange={(e) => update({ avoidExtremes: e.target.checked })}
          />
          所有因子同時處於高或低水準的組合做不出來
        </label>
      )}
      <div className="actions">
        <button type="button" disabled={action.busy || factors.length === 0} onClick={() => void action.run(ask)}>
          推薦方法
        </button>
      </div>
      <ErrorBox error={action.error} />
      {result && (
        <div aria-live="polite">
          {result.advice.length > 0 && (
            <div className="notice warning" role="note">
              {result.advice.join('')}
            </div>
          )}
          {result.recommendations.length > 0 && (
            <>
              {choices(result.recommendations.slice(0, SHOWN), 1)}
              {result.recommendations.length > SHOWN && (
                <details>
                  <summary>其他可行方法（{result.recommendations.length - SHOWN}）</summary>
                  {choices(result.recommendations.slice(SHOWN), SHOWN + 1)}
                </details>
              )}
              <p className="note">分數依固定規則計算，只用來排序，不是統計上較優的機率。請依實際條件自行確認。</p>
            </>
          )}
          <details>
            <summary>不適用的方法與原因（{result.excluded.length}）</summary>
            <ul>
              {result.excluded.map((item) => (
                <li key={item.method_id}>
                  <strong>{METHOD_NAMES[item.method_id]}</strong>：{item.reason}
                </li>
              ))}
            </ul>
          </details>
        </div>
      )}
    </details>
  )
}
