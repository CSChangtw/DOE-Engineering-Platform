import { useState } from 'react'
import {
  ApiError,
  get,
  post,
  type Catalog,
  type Design,
  type DesignPreview,
  type DesignRequest,
  type Factor,
  type Project,
} from '../api'
import { DesignDetails } from '../components/DesignDetails'
import { RunTable } from '../components/RunTable'
import { Card, ErrorBox, Field, Loading, Warnings } from '../components/ui'
import { METHOD_NAMES, MODELS, parseNumber, roman } from '../format'
import { go, useAction, useLoad } from '../hooks'
import { describeFactor } from './ProjectPage'

const HINTS: Record<string, string> = {
  D01: '所有水準的完整組合。適合因子少，或含類別因子的情況。',
  D02: '3–10 個因子，每個因子兩個水準。只做全因子的一部分，適合從許多因子中篩選重要的。',
  D03: '用標準直交表以較少試驗比較各因子的水準，可做 S/N 比分析。適合每個因子 2–5 個水準。',
  D06: '3–8 個配方成分，用量合計固定，例如膠結材中水泥、爐石粉與飛灰的比例。',
  D09: '3–7 個連續因子，用於二次模型，不包含所有因子同時處於極端的組合。',
  D10: '2–8 個連續因子，用於二次模型。軸點可能超出高低水準，請留意可行性。',
}

const DEFAULTS = {
  replicates: '1',
  blocking: false,
  center: { D02: '0', D06: '3', D09: '3', D10: '5' } as Record<string, string>,
  screening: 'auto',
  array: 'auto',
  mixture: 'simplex_lattice',
  degree: '2',
  total: '1',
  model: 'quadratic',
  axialPoints: false,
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
  if (method in form.center) options.center_points = integer('中心點數', form.center[method])
  if (method === 'D02' && form.screening !== 'auto') options.fraction = Number(form.screening)
  if (method === 'D03') options.array = form.array
  if (method === 'D06') {
    const total = parseNumber(form.total)
    if (total === null || !Number.isFinite(total)) throw new ApiError('配方總量必須是數值。')
    Object.assign(options, {
      design: form.mixture,
      total,
      model: form.model,
      axial_points: form.axialPoints,
    })
    if (form.mixture === 'simplex_lattice') options.degree = Number(form.degree)
  }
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
    const [project, factors, catalog] = await Promise.all([
      get<Project>(`projects/${id}`),
      get<Factor[]>(`projects/${id}/factors`),
      get<Catalog>('doe/catalog'),
    ])
    return { project, factors, catalog }
  })
  const [excluded, setExcluded] = useState<string[]>([])
  const [picked, setMethod] = useState<string>()
  const [form, setForm] = useState(DEFAULTS)
  const [preview, setPreview] = useState<{ request: DesignRequest; result: DesignPreview }>()
  const action = useAction()
  if (!data) return <Loading error={error} />
  const mixtures = data.factors.filter((factor) => factor.type === 'mixture')
  // Components suit only mixture designs, and other factors only the other designs.
  const method = picked ?? (mixtures.length > 0 && mixtures.length === data.factors.length ? 'D06' : 'D10')
  const usable = (factor: Factor) => (factor.type === 'mixture') === (method === 'D06')
  const selected = data.factors.filter((factor) => usable(factor) && !excluded.includes(factor.factor_id))
  const fractions = data.catalog.fractions.filter((item) => item.factors === selected.length)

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
                checked={selected.includes(factor)}
                disabled={!usable(factor)}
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
                <small>
                  {describeFactor(factor)}
                  {!usable(factor) && '；不適用於所選方法'}
                </small>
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
                {['D10', 'D09', 'D01', 'D02', 'D03', 'D06'].map((key) => (
                  <option key={key} value={key}>
                    {METHOD_NAMES[key]}
                  </option>
                ))}
              </select>
            </Field>
            {method in form.center && (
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
            {method === 'D02' && fractions.length > 0 && (
              <Field label="試驗規模" hint="解析度越高，效應之間的混淆越少">
                <select value={form.screening} onChange={(e) => update({ screening: e.target.value })}>
                  <option value="auto">自動選擇（建議）</option>
                  {fractions.map((item) => (
                    <option key={item.fraction} value={item.fraction}>
                      {item.runs} 次，解析度 {roman(item.resolution)}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {method === 'D03' && (
              <Field label="直交表">
                <select value={form.array} onChange={(e) => update({ array: e.target.value })}>
                  <option value="auto">自動選擇最小的直交表</option>
                  {data.catalog.arrays.map((item) => (
                    <option key={item.name} value={item.name}>
                      {item.name}：{item.runs} 次
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {method === 'D06' && (
              <>
                <Field label="配方設計類型">
                  <select value={form.mixture} onChange={(e) => update({ mixture: e.target.value })}>
                    <option value="simplex_lattice">單體格子</option>
                    <option value="simplex_centroid">單體形心</option>
                    <option value="extreme_vertices">極端頂點（有上限限制時）</option>
                  </select>
                </Field>
                {form.mixture === 'simplex_lattice' && (
                  <Field label="格子階數">
                    <select value={form.degree} onChange={(e) => update({ degree: e.target.value })}>
                      {['1', '2', '3', '4'].map((value) => (
                        <option key={value}>{value}</option>
                      ))}
                    </select>
                  </Field>
                )}
                <Field label="配方總量" hint="比例填 1，百分比填 100，或填固定的總重量">
                  <input
                    inputMode="decimal"
                    value={form.total}
                    onChange={(e) => update({ total: e.target.value })}
                  />
                </Field>
                <Field label="預定使用的模型">
                  <select value={form.model} onChange={(e) => update({ model: e.target.value })}>
                    {Object.entries(MODELS).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
              </>
            )}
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
            {method === 'D06' && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={form.axialPoints}
                  onChange={(e) => update({ axialPoints: e.target.checked })}
                />
                加入內部點（頂點與中心的中點），讓三種成分都有的配方預測更可靠
              </label>
            )}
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
            `${preview.request.method === 'D06' ? MODELS[preview.request.design_options.model as string] : '二次'}模型的殘差自由度 ${diagnostics.residual_df}，其中失適性 ${diagnostics.lack_of_fit_df}、純誤差 ${diagnostics.pure_error_df}。`
          }
        >
          <Warnings items={preview.result.warnings} />
          <DesignDetails details={preview.result.details} />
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
