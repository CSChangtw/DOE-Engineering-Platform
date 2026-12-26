import type { ConfirmationStatus, FactorSpec, GoalKind } from './api'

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

export const date = (iso: string) =>
  new Date(iso).toLocaleString('zh-TW', { dateStyle: 'medium', timeStyle: 'short' })

export const METHOD_NAMES: Record<string, string> = {
  D01: '全因子設計',
  D09: 'Box-Behnken 設計',
  D10: '中央合成設計',
}

export const POINT_TYPES: Record<string, string> = {
  factorial: '因子點',
  axial: '軸點',
  center: '中心點',
  edge: '邊點',
}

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
