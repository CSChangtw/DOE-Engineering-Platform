import type { ConfirmationStatus, FactorSpec, GoalKind, SignalGoal } from './api'

export function num(value: number | null | undefined, digits = 4): string {
  if (value === null || value === undefined) return '—'
  if (value === 0) return '0'
  const size = Math.abs(value)
  if (size >= 1e6 || size < 1e-4) return value.toExponential(2)
  return String(Number(value.toPrecision(size >= 1000 ? 6 : digits)))
}

export function pValue(p: number | null): string {
  if (p === null) return '—'
  return p < 0.0001 ? '<0.0001' : p.toFixed(4)
}

/** "p = 0.0123" or "p < 0.0001", for use in a sentence. */
export const pText = (p: number | null) => (p !== null && p < 0.0001 ? 'p < 0.0001' : `p = ${pValue(p)}`)

export const date = (iso: string) =>
  new Date(iso).toLocaleString('zh-TW', { dateStyle: 'medium', timeStyle: 'short' })

export const METHOD_NAMES: Record<string, string> = {
  D00: '登錄的既有試驗',
  D01: '全因子設計',
  D02: '部分因子設計',
  D03: '田口式設計',
  D04: '迴歸正交設計',
  D05: '多項式迴歸設計',
  D06: '配方設計',
  D07: '均勻設計',
  D08: '反應曲面法',
  D09: 'Box-Behnken 設計',
  D10: '中央合成設計',
}

export const POINT_TYPES: Record<string, string> = {
  factorial: '因子點',
  axial: '軸點',
  center: '中心點',
  edge: '邊點',
  vertex: '頂點',
  blend: '混合點',
  optimal: '最適點',
  uniform: '均勻點',
  recorded: '登錄的組合',
}

export const MODELS: Record<string, string> = {
  linear: '一次',
  quadratic: '二次',
  cubic: '三次',
  special_cubic: '特殊三次',
}

export const SIGNAL_GOALS: Record<SignalGoal, string> = {
  larger: '望大（越高越好）',
  smaller: '望小（越低越好）',
  nominal: '望目（接近目標且穩定）',
}

export const roman = (value: number) =>
  ({ 3: 'III', 4: 'IV', 5: 'V', 6: 'VI', 7: 'VII', 8: 'VIII', 9: 'IX', 10: 'X' })[value] ?? String(value)

export const GOALS: Record<GoalKind, string> = {
  maximize: '越高越好',
  minimize: '越低越好',
  target: '接近目標值',
  range: '限制範圍',
}

export const CONFIRMATION_STATUS: Record<ConfirmationStatus, string> = {
  pending: '數據未齊全',
  confirmed: '確認通過',
  not_confirmed: '確認未通過',
}

/** Project and system roles share no names, except that both appear in the audit trail. */
export const ROLES: Record<string, string> = {
  owner: '負責人',
  editor: '編輯者',
  viewer: '檢視者',
  admin: '系統管理員',
  member: '一般使用者',
}

export const by = (name: string | null) => (name ? `；${name}` : '')

export const interval = (range: [number, number] | null) =>
  range ? `${num(range[0])} 至 ${num(range[1])}` : '—'

export const age = (days: number) => (days === 0 ? '新拌' : `${days} 天`)

export function withUnit(name: string, factors: FactorSpec[]): string {
  const unit = factors.find((factor) => factor.name === name)?.unit
  return unit ? `${name}（${unit}）` : name
}

/** Parse a number typed by the user; blank gives null, anything else invalid gives NaN. */
export function parseNumber(text: string): number | null {
  const trimmed = text.trim()
  return trimmed === '' ? null : Number(trimmed)
}

export const SKILL_CATEGORIES: Record<string, string> = {
  planning: '規劃',
  'doe-design': '設計方法',
  analysis: '統計分析',
  validation: '模型驗證',
  optimization: '最佳化',
  domain: '工程材料',
  report: '報告',
}

export const ORIGINS = { platform: '平台', custom: '自訂' }
