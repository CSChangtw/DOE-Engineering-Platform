import { useState } from 'react'
import {
  ApiError,
  get,
  post,
  type Design,
  type DesignPreview,
  type DesignRequest,
  type Factor,
  type Project,
} from '../api'
import { RunTable } from '../components/RunTable'
import { Card, ErrorBox, Field, Loading, Warnings } from '../components/ui'
import { METHOD_NAMES, parseNumber } from '../format'
import { go, useAction, useLoad } from '../hooks'
import { describeFactor } from './ProjectPage'

const HINTS: Record<string, string> = {
  D01: '所有水準的完整組合。適合因子少，或含類別因子的情況。',
  D09: '3–7 個連續因子，用於二次模型，不包含所有因子同時處於極端的組合。',
  D10: '2–8 個連續因子，用於二次模型。軸點可能超出高低水準，請留意可行性。',
}

const DEFAULTS = {
  replicates: '1',
  blocking: false,
  center: { D09: '3', D10: '5' } as Record<string, string>,
  alpha: 'rotatable',
  customAlpha: '1.5',
  scaling: 'circumscribed',
  fraction: '0',
  randomize: true,
  seed: '',
}

function integer(label: string, text: string): number {
  const value = parseNumber(text)
  if (value === null || !Number.isInteger(value)) throw new ApiError(`${label}必須是整數。`)
  return value
}

function buildOptions(method: string, form: typeof DEFAULTS, factorCount: number) {
  const options: Record<string, unknown> = {
    replicates: integer('重複次數', form.replicates),
    randomize: form.randomize,
  }
  if (form.blocking) options.blocking = 'replicate'
  if (form.randomize && form.seed.trim()) options.random_seed = integer('亂數種子', form.seed)
  if (method !== 'D01') options.center_points = integer('中心點數', form.center[method])
  if (method === 'D10') {
    options.scaling = form.scaling
    options.alpha = form.alpha
    if (form.alpha === 'custom') {
      const alpha = parseNumber(form.customAlpha)
      if (alpha === null || !Number.isFinite(alpha)) throw new ApiError('軸點距離必須是數值。')
      options.alpha = alpha
    }
    if (factorCount >= 5) options.fraction = Number(form.fraction)
  }
  return options
}

export function NewDesignPage({ id }: { id: string }) {
  const { data, error } = useLoad(id, async () => {
    const [project, factors] = await Promise.all([
      get<Project>(`projects/${id}`),
      get<Factor[]>(`projects/${id}/factors`),
    ])
    return { project, factors }
  })
  const [excluded, setExcluded] = useState<string[]>([])
  const [method, setMethod] = useState('D10')
  const [form, setForm] = useState(DEFAULTS)
  const [preview, setPreview] = useState<{ request: DesignRequest; result: DesignPreview }>()
  const action = useAction()
  if (!data) return <Loading error={error} />
  const selected = data.factors.filter((factor) => !excluded.includes(factor.factor_id))

  // Any change makes the preview out of date, so it is cleared.
  const update = (change: Partial<typeof DEFAULTS>) => {
    setForm({ ...form, ...change })
    setPreview(undefined)
  }

  async function generate() {
    setPreview(undefined)
    const request: DesignRequest = {
      project_id: id,
      method,
      factors: selected.map(({ factor_id: _, ...factor }) => factor),
      design_options: buildOptions(method, form, selected.length),
    }
    const result = await post<DesignPreview>('designs/preview', request)
    // Keep the seed, so that what is saved is exactly what was previewed.
    if (result.random_seed !== null) request.design_options.random_seed = result.random_seed
    setPreview({ request, result })
  }

  async function save() {
    const design = await post<Design>('designs', preview!.request)
    go(`designs/${design.design_id}`)
  }

  const diagnostics = preview?.result.details.diagnostics
  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${id}`}>{data.project.name}</a> / 新設計
      </div>
      <h1>產生實驗設計</h1>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void action.run(generate)
        }}
      >
        <Card title="1. 選擇因子">
          {data.factors.map((factor) => (
            <label key={factor.factor_id} className="check">
              <input
                type="checkbox"
                checked={!excluded.includes(factor.factor_id)}
                onChange={(event) => {
                  setExcluded(
                    event.target.checked
                      ? excluded.filter((item) => item !== factor.factor_id)
                      : [...excluded, factor.factor_id],
                  )
                  setPreview(undefined)
                }}
              />
              <span>
                {factor.name}
                <small>{describeFactor(factor)}</small>
              </span>
            </label>
          ))}
        </Card>
        <Card title="2. 選擇方法" note={HINTS[method]}>
          <div className="form">
            <Field label="設計方法">
              <select
                value={method}
                onChange={(event) => {
                  setMethod(event.target.value)
                  setPreview(undefined)
                }}
              >
                {['D10', 'D09', 'D01'].map((key) => (
                  <option key={key} value={key}>
                    {METHOD_NAMES[key]}
                  </option>
                ))}
              </select>
            </Field>
            {method !== 'D01' && (
              <Field label="中心點數" hint="重複的中心點用來估計純誤差">
                <input
                  inputMode="numeric"
                  value={form.center[method]}
                  onChange={(e) => update({ center: { ...form.center, [method]: e.target.value } })}
                />
              </Field>
            )}
            <Field label="整組重複次數" hint="每次重複都要重新拌和">
              <input
                inputMode="numeric"
                value={form.replicates}
                onChange={(e) => update({ replicates: e.target.value })}
              />
            </Field>
            {method === 'D10' && (
              <>
                <Field label="軸點位置">
                  <select value={form.alpha} onChange={(e) => update({ alpha: e.target.value })}>
                    <option value="rotatable">可旋轉</option>
                    <option value="face">面心（不超出高低水準）</option>
                    <option value="spherical">球面</option>
                    <option value="custom">自訂距離</option>
                  </select>
                </Field>
                {form.alpha === 'custom' && (
                  <Field label="軸點距離（編碼值）">
                    <input
                      inputMode="decimal"
                      value={form.customAlpha}
                      onChange={(e) => update({ customAlpha: e.target.value })}
                    />
                  </Field>
                )}
                <Field label="高低水準的意義">
                  <select value={form.scaling} onChange={(e) => update({ scaling: e.target.value })}>
                    <option value="circumscribed">因子點的位置（軸點會超出）</option>
                    <option value="inscribed">不可超出的範圍（設計縮進範圍內）</option>
                  </select>
                </Field>
                {selected.length >= 5 && (
                  <Field label="部分因子">
                    <select value={form.fraction} onChange={(e) => update({ fraction: e.target.value })}>
                      <option value="0">完整因子</option>
                      <option value="1">二分之一</option>
                      {selected.length === 8 && <option value="2">四分之一</option>}
                    </select>
                  </Field>
                )}
              </>
            )}
          </div>
          <details>
            <summary>進階選項</summary>
            <label className="check">
              <input
                type="checkbox"
                checked={form.blocking}
                onChange={(e) => update({ blocking: e.target.checked })}
              />
              以每次重複為一個區集（例如不同日期或材料批次）
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={form.randomize}
                onChange={(e) => update({ randomize: e.target.checked })}
              />
              隨機化試驗順序（建議）
            </label>
            {form.randomize && (
              <div className="form">
                <Field label="亂數種子（選填）" hint="留白時自動產生並記錄">
                  <input
                    inputMode="numeric"
                    value={form.seed}
                    onChange={(e) => update({ seed: e.target.value })}
                  />
                </Field>
              </div>
            )}
          </details>
          <div className="actions">
            <button className="primary" disabled={action.busy || selected.length === 0}>
              預覽設計
            </button>
          </div>
          <ErrorBox error={action.error} />
        </Card>
      </form>
      {preview && (
        <Card
          title={`3. 確認設計：共 ${preview.result.design_size} 次試驗`}
          note={
            diagnostics &&
            `二次模型的殘差自由度 ${diagnostics.residual_df}，其中失適性 ${diagnostics.lack_of_fit_df}、純誤差 ${diagnostics.pure_error_df}。`
          }
        >
          <Warnings items={preview.result.warnings} />
          <h3>試驗組合</h3>
          <RunTable runs={preview.result.design_matrix} factors={preview.request.factors} />
          <div className="actions">
            <button className="primary" disabled={action.busy} onClick={() => void action.run(save)}>
              確認並保存設計
            </button>
            <span className="note">保存後不能修改或刪除。</span>
          </div>
        </Card>
      )}
    </>
  )
}
