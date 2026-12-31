export type Setting = number | string

export type ProjectRole = 'owner' | 'editor' | 'viewer'

export interface User {
  user_id: string
  username: string
  display_name: string
  role: 'admin' | 'member'
  active: boolean
  must_change_password: boolean
}

export interface Member {
  user_id: string
  username: string
  display_name: string
  role: ProjectRole
  active: boolean
}

export interface AuditEntry {
  created_at: string
  user: string | null
  operation: string
  object_type: string | null
  first: string | null
  last: string | null
  count: number
  details: Record<string, unknown>
}

export interface AgentStatus {
  configured: boolean
  model: string | null
  tokens_this_month: number
  monthly_limit: number
}

export interface AgentAction {
  action_id: string
  tool: string
  status: 'done' | 'error' | 'pending' | 'confirmed' | 'rejected' | 'replaced' | 'failed'
  summary: string
  notes: string[]
  input: Record<string, unknown>
  result_id: string | null
}

export interface AgentTaskSummary {
  task_id: string
  project_id: string
  title: string
  status: 'running' | 'idle' | 'failed'
  created_at: string
  created_by: string | null
  pending: number
}

export interface AgentTask extends AgentTaskSummary {
  error: string | null
  can_continue: boolean
  entries: { source: 'user' | 'assistant'; text: string; created_at: string; actions: AgentAction[] }[]
}

export interface Skill {
  skill_id: string
  name: string
  category: string
  engine: string
  description: string
  enabled: boolean
  version: string
  origin: 'platform' | 'custom'
  newer: string | null
}

export interface SkillVersionSummary {
  version_id: string
  version: string
  origin: 'platform' | 'custom'
  status: 'draft' | 'published' | 'archived'
  current: boolean
  note: string
  created_at: string
  created_by: string | null
  published_at: string | null
}

export interface SkillDetail extends Skill {
  versions: SkillVersionSummary[]
}

export interface SkillVersion extends SkillVersionSummary {
  description: string
  text: string
  problems: string[]
  diff: string[]
}

export interface BackupStatus {
  configured: boolean
  healthy: boolean
  count: number
  last: string | null
  size: number | null
  error: string | null
}

export interface Project {
  project_id: string
  name: string
  description: string | null
  domain: string
  role: ProjectRole
  created_by: string | null
}

export interface FactorSpec {
  name: string
  type: 'continuous' | 'categorical' | 'mixture'
  unit?: string | null
  low?: number | null
  high?: number | null
  levels?: Setting[] | null
  limit_min?: number | null
  limit_max?: number | null
}

export interface Factor extends FactorSpec {
  factor_id: string
}

/** `components` is given only when other factors take part. */
export interface Mixture {
  total: number
  components?: string[]
}

/** low <= sum of multiplier × factor <= high */
export interface ConstraintSpec {
  terms: Record<string, number>
  low: number | null
  high: number | null
}

export interface Constraint extends ConstraintSpec {
  constraint_id: string
  label: string
  missing_factors: string[]
}

export interface Run {
  run_order: number
  std_order: number
  replicate: number
  block: number | null
  point_type: string
  coded: Record<string, number>
  actual: Record<string, Setting>
}

export interface Catalog {
  fractions: { factors: number; fraction: number; runs: number; resolution: number }[]
  arrays: { name: string; runs: number; column_levels: number[] }[]
}

export interface ModelChoice {
  type: string
  include_interactions: boolean
}

export interface Recommendation {
  method_id: string
  method: string
  score: number
  design_size: number
  design_options: Record<string, unknown>
  reason: string[]
  limitations: string[]
  criteria: { name: string; weight: number; score: number; basis: string }[]
}

export interface RecommendationResult {
  recommendations: Recommendation[]
  excluded: { method_id: string; reason: string }[]
  advice: string[]
}

export interface PathPoint {
  settings: Record<string, number>
  predicted: number
  inside: boolean
}

export interface ModelDiagnostics {
  model: string
  residual_df: number
  lack_of_fit_df: number
  pure_error_df: number
}

export interface DesignPreview {
  design_size: number
  random_seed: number | null
  warnings: string[]
  constraints: ConstraintSpec[]
  details: {
    /** How many recorded combinations break the limits below. */
    outside_constraints?: number
    /** Limits that every run was checked against. */
    constraints?: (ConstraintSpec & { label: string })[]
    diagnostics?: ModelDiagnostics
    /** D02 */
    resolution?: number
    generators?: string[]
    alias_chains?: string[][]
    /** D03 */
    array?: string
    columns?: Record<string, number>
    /** D06 */
    mixture?: Mixture
    model?: string
    /** D04, D05, D07 and D08 */
    suggested_model?: ModelChoice
    alpha?: number
    /** D04 */
    order?: 1 | 2
    orthogonality?: {
      terms: string[]
      xtx: number[][]
      max_off_diagonal: number
      orthogonal: boolean
      rank: number
      condition_number: number
    }
    /** D05 */
    optimality?: {
      criterion: 'D' | 'I'
      candidates: number
      repeats: number
      d_efficiency: number
      average_variance: number
      max_variance: number
    }
    /** D07 */
    uniformity?: {
      construction: 'u_table' | 'u_star' | 'optimized' | 'constrained'
      table: string | null
      generators: number[] | null
      centered_l2?: number
      random_centered_l2?: number
      energy_distance?: number
      random_energy_distance?: number
      max_correlation: number
    }
    /** D08 */
    stage?: 'first_order' | 'second_order'
  }
  design_matrix: Run[]
}

export interface DesignSummary {
  design_id: string
  project_id: string
  method_id: string
  method: string
  design_size: number
  random_seed: number | null
  created_at: string
  created_by: string | null
}

export interface Design extends DesignSummary, DesignPreview {
  role: ProjectRole
  factors: FactorSpec[]
  engine_version: string
}

export interface DesignRequest {
  project_id: string
  method: string
  factors: FactorSpec[]
  constraints?: ConstraintSpec[]
  design_options: Record<string, unknown>
}

export interface DataRow {
  run_order: number
  batch: string
  specimen: string
  value: number
}

export interface Measurement extends DataRow {
  response_id: string
  response: string
  age_days: number
  unit: string | null
  version: number
  correction_reason: string | null
  created_at: string
  created_by: string | null
}

export interface AnalysisSummary {
  analysis_id: string
  design_id: string
  response: string
  age_days: number
  created_at: string
  created_by: string | null
}

export interface AnovaRow {
  source: string
  df: number
  ss: number
  ms: number | null
  f: number | null
  p: number | null
}

export interface Coefficient {
  term: string
  estimate: number
  std_error: number | null
  t: number | null
  p: number | null
  ci_low: number | null
  ci_high: number | null
  vif?: number | null
}

export interface TestResult {
  test: string
  statistic: number
  p: number
}

export interface Analysis extends AnalysisSummary {
  request: {
    model: { type: string; include_interactions: boolean; interactions?: [string, string][] | null }
    exclude: { response_id: string; reason: string }[]
  }
  trace: { packages: Record<string, string>; input_data_hash: string; analysis_version: string }
  data: {
    run_order: number
    batch: string
    mean: number
    actual: Record<string, Setting>
    specimens: { response_id: string; value: number }[]
  }[]
  result: {
    summary: {
      observations: number
      residual_df: number
      rmse: number
      r2: number
      adjusted_r2: number
      aic: number | null
      bic: number | null
    }
    anova: AnovaRow[]
    lack_of_fit: {
      pure_error: { df: number; ss: number; ms: number } | null
      lack_of_fit: AnovaRow | null
      note: string | null
    }
    coefficients: Coefficient[]
    cross_validation: { rmse: number | null; predicted_r2: number | null }
    diagnostics: {
      normality: TestResult | null
      equal_variance: TestResult | null
      observations: {
        fitted: number
        residual: number
        normal_score: number
        leverage: number
        externally_studentized: number | null
        cooks_distance: number | null
      }[]
    }
    descriptive: {
      batches: number
      specimens: number
      mean: number
      std: number | null
      cv_percent: number | null
      min: number
      max: number
      within_batch_std: number | null
    }
    coding: Record<string, { center: number; unit: number }>
    /** Absent in analyses made before actual proportions could be recorded. */
    measured_batches?: number
    mixture?: Mixture
    constraints?: (ConstraintSpec & { label: string })[]
    /** Quadratic models; null when each category has its own surface. */
    canonical?: {
      nature: 'maximum' | 'minimum' | 'saddle'
      ridge: boolean
      inside: boolean
      settings: Record<string, number>
      predicted: number
      axes: { eigenvalue: number; direction: Record<string, number> }[]
    } | null
    /** First-order models. */
    steepest?: { base_factor: string; significant: boolean; ascent: PathPoint[]; descent: PathPoint[] } | null
    warnings: string[]
  }
}

export interface ReadingPoint {
  kind: 'good' | 'info' | 'caution' | 'problem'
  text: string
}

export interface Interpretation {
  level: 'usable' | 'caution' | 'not_usable' | 'unknown'
  verdict: string
  reliability: ReadingPoint[]
  effects: ReadingPoint[]
  next_steps: string[]
}

export interface Surface {
  x: number[]
  y: number[]
  fixed: Record<string, Setting>
  balance: string | null
  predicted: (number | null)[][]
}

export type GoalKind = 'maximize' | 'minimize' | 'target' | 'range'

export interface Criterion {
  name: string | null
  analysis_id: string | null
  formula: string | null
  unit: string | null
  goal: GoalKind
  low: number | null
  high: number | null
  target: number | null
  importance: number
}

export interface FactorLimit {
  low?: number | null
  high?: number | null
  levels?: string[] | null
}

export interface OptimizationRequest {
  design_id: string
  criteria: Criterion[]
  factor_limits: Record<string, FactorLimit>
  confirmation_batches: number
}

export interface CriterionResult {
  name: string
  unit: string | null
  source: 'model' | 'formula'
  goal: GoalKind
  value: number
  desirability: number | null
  satisfied: boolean
  mean_interval: [number, number] | null
  batch_interval: [number, number] | null
  confirmation_interval: [number, number] | null
}

export interface Solution {
  settings: Record<string, Setting>
  desirability: number
  criteria: CriterionResult[]
}

export interface OptimizationSummary {
  optimization_id: string
  design_id: string
  created_at: string
  created_by: string | null
  criteria: string[]
  desirability: number
}

export interface Optimization extends Omit<OptimizationSummary, 'criteria'> {
  request: OptimizationRequest
  solution: Solution
  pareto: { settings: Record<string, Setting>; values: number[]; desirability: number }[]
  warnings: string[]
}

export interface Mix {
  mix_id: string
  run_order: number
  batch: string
  actual: Record<string, number>
}

export type ConfirmationStatus = 'pending' | 'confirmed' | 'not_confirmed'

export type SignalGoal = 'larger' | 'smaller' | 'nominal'

export interface SignalSummary {
  signal_id: string
  design_id: string
  response: string
  age_days: number
  goal: SignalGoal
  created_at: string
  created_by: string | null
}

export interface SignalAnalysis extends SignalSummary {
  request: { exclude: { response_id: string; reason: string }[] }
  trace: { input_data_hash: string; analysis_version: string }
  result: {
    replication: 'batch' | 'specimen' | 'none'
    runs: {
      settings: Record<string, Setting>
      values: number[]
      mean: number
      std: number | null
      signal_to_noise: number
    }[]
    factors: {
      name: string
      levels: { level: Setting; signal_to_noise: number; mean: number }[]
      delta: number
      rank: number
      best: Setting
      /** Levels sharing the highest ratio; absent in analyses made before ties were noted. */
      ties?: Setting[]
    }[]
    anova: (AnovaRow & { contribution: number | null })[]
    optimum: { settings: Record<string, Setting>; signal_to_noise: number; mean: number; tested: boolean }
    warnings: string[]
  }
}

export interface Report {
  report_id: string
  title: string
  created_at: string
  created_by: string | null
  files: { format: 'docx' | 'pdf' | 'html'; size: number; sha256: string }[]
}

export interface ConfirmationSummary {
  confirmation_id: string
  optimization_id: string
  design_id: string
  created_at: string
  created_by: string | null
  settings: Record<string, Setting>
  planned_batches: number
  status: ConfirmationStatus
}

export interface CriterionCheck {
  name: string
  unit: string | null
  source: 'model' | 'formula'
  analysis_id: string | null
  goal: GoalKind
  predicted: number | null
  interval: [number, number] | null
  measured: number | null
  inside: boolean | null
  meets_goal: boolean | null
  batches: { batch: string; mean: number; specimens: number; meets_goal: boolean }[]
}

export interface ConfirmationValue {
  value_id: string
  analysis_id: string
  batch: string
  specimen: string
  value: number
  correction_reason: string | null
  superseded: boolean
  created_at: string
  created_by: string | null
}

export interface Confirmation extends ConfirmationSummary {
  planned: Solution
  checks: CriterionCheck[]
  warnings: string[]
  mixes: {
    batch: string
    actual: Record<string, number>
    correction_reason: string | null
    superseded: boolean
    created_at: string
  }[]
  values: ConfirmationValue[]
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly lines: string[] = [],
    readonly status?: number,
  ) {
    super(message)
  }
}

/** Turn the `details` of an API error into readable lines. */
function detailLines(details: Record<string, unknown>): string[] {
  const { errors, duplicates, closest, ...rest } = details
  const lines: string[] = []
  for (const item of (errors ?? []) as { row?: number; field?: string; reason: string }[]) {
    lines.push(`${item.row ? `第 ${item.row} 列` : item.field}：${item.reason}`)
  }
  for (const item of (duplicates ?? []) as DataRow[]) {
    lines.push(`試驗順序 ${item.run_order}、拌次 ${item.batch}、試體 ${item.specimen}`)
  }
  for (const [name, value] of Object.entries((closest ?? {}) as Record<string, number | null>)) {
    lines.push(`最接近的組合，${name}：${value ?? '無法計算'}`)
  }
  const labels: Record<string, string> = {
    criterion: '項目',
    problems: '問題',
    formula: '公式',
    reason: '原因',
    value: '值',
    target: '目標值',
    levels: '可用水準',
    factors: '因子',
    batch: '拌次',
    specimen: '試體',
    role: '您的角色',
    required_role: '需要的角色',
    username: '帳號',
    id: '編號',
    retry_after_seconds: '等待秒數',
    factor: '因子',
    count: '筆數',
    axial_low: '軸點下限',
    axial_high: '軸點上限',
    limit_min: '可行下限',
    limit_max: '可行上限',
    existing_unit: '既有單位',
    unit: '單位',
    low: '低水準',
    high: '高水準',
    min: '最小值',
    max: '最大值',
    observations: '獨立拌次數',
    model_columns: '模型項數',
    required_runs: '所需試驗次數',
    max_runs: '上限',
    minimum: '最少',
    maximum: '最多',
    available_ages: '可用齡期',
    example: '例如這個組合',
  }
  const show = (value: unknown) =>
    typeof value === 'number'
      ? String(Number(value.toPrecision(6)))
      : (({ owner: '負責人', editor: '編輯者', viewer: '檢視者' })[String(value)] ?? String(value))
  for (const [key, value] of Object.entries(rest)) {
    if (value === null) continue
    lines.push(`${labels[key] ?? key}：${Array.isArray(value) ? value.map(show).join('、') : typeof value === 'object' ? JSON.stringify(value) : show(value)}`)
  }
  return lines
}

let signedOut: (() => void) | undefined

/** Call `listener` when the server no longer accepts the session. Returns a cleanup function. */
export function onSignedOut(listener: () => void) {
  signedOut = listener
  return () => {
    signedOut = undefined
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    // The header proves to the server that the request comes from this page; see backend deps.py.
    const headers = { ...init?.headers, 'x-requested-with': 'doe-web' }
    response = await fetch(`/api/v1/${path}`, { ...init, headers })
  } catch {
    throw new ApiError('無法連線到伺服器，請確認後端已啟動。')
  }
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)
  if (response.ok && body !== null) return body as T
  if (body?.error) {
    if (response.status === 401 && path !== 'auth/session') signedOut?.()
    throw new ApiError(body.error.message, detailLines(body.error.details), response.status)
  }
  throw new ApiError(`伺服器沒有正常回應（${response.status}），請確認後端已啟動。`)
}

export const get = <T>(path: string) => request<T>(path)
export const remove = (path: string) => request<void>(path, { method: 'DELETE' })
const send = <T>(method: string, path: string, body: unknown) =>
  request<T>(path, { method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
export const post = <T>(path: string, body: unknown) => send<T>('POST', path, body)
/** For download links, which send the session cookie by themselves. */
export const fileUrl = (path: string) => `/api/v1/${path}`
export const put = <T>(path: string, body: unknown) => send<T>('PUT', path, body)
export const patch = <T>(path: string, body: unknown) => send<T>('PATCH', path, body)
export const upload = <T>(path: string, file: File) =>
  request<T>(path, { method: 'POST', body: file })

/** Load every page of a list endpoint. */
export async function getAll<T>(path: string): Promise<T[]> {
  const size = 200
  const items: T[] = []
  for (;;) {
    const page = await get<T[]>(
      `${path}${path.includes('?') ? '&' : '?'}limit=${size}&offset=${items.length}`,
    )
    items.push(...page)
    if (page.length < size) return items
  }
}
