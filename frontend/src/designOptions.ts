/** Design options between the form on the page, which holds text, and the API. */

import { ApiError } from './api'
import { parseNumber } from './format'

export const DEFAULTS = {
  replicates: '1',
  blocking: false,
  center: { D02: '0', D04: '3', D06: '3', D09: '3', D10: '5' } as Record<string, string>,
  screening: 'auto',
  order: '2',
  polynomial: 'quadratic',
  polynomialInteractions: true,
  criterion: 'D',
  runs: '',
  repeats: '3',
  uniformRuns: '',
  construction: 'auto',
  stage: 'first_order',
  surface: 'ccd',
  surfaceCenter: '',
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

export type DesignForm = typeof DEFAULTS

function integer(label: string, text: string): number {
  const value = parseNumber(text)
  if (value === null || !Number.isInteger(value)) throw new ApiError(`${label}必須是整數。`)
  return value
}

export function buildOptions(method: string, form: DesignForm, factorCount: number, combined = false) {
  const options: Record<string, unknown> = {
    replicates: integer('重複次數', form.replicates),
    randomize: form.randomize,
  }
  if (form.blocking) options.blocking = 'replicate'
  if (form.randomize && form.seed.trim()) options.random_seed = integer('亂數種子', form.seed)
  if (method in form.center && !combined) options.center_points = integer('中心點數', form.center[method])
  if (method === 'D02' && form.screening !== 'auto') options.fraction = Number(form.screening)
  if (method === 'D04') options.order = Number(form.order)
  if (method === 'D05') {
    options.model = form.polynomial
    options.interactions = form.polynomialInteractions
    options.criterion = form.criterion
    options.repeats = integer('重複點數', form.repeats)
    if (form.runs.trim()) options.runs = integer('試驗次數', form.runs)
  }
  if (method === 'D07') {
    options.construction = form.construction
    if (form.uniformRuns.trim()) options.runs = integer('試驗次數', form.uniformRuns)
  }
  if (method === 'D08') {
    options.stage = form.stage
    if (form.stage === 'second_order') options.design = form.surface
    if (form.surfaceCenter.trim()) options.center_points = integer('中心點數', form.surfaceCenter)
  }
  if (method === 'D03') options.array = form.array
  if (method === 'D06') {
    const total = parseNumber(form.total)
    if (total === null || !Number.isFinite(total)) throw new ApiError('配方總量必須是數值。')
    if (combined) {
      Object.assign(options, {
        design: 'combined',
        total,
        model: form.model,
        interactions: form.polynomialInteractions,
        criterion: form.criterion,
        repeats: integer('重複點數', form.repeats),
      })
      if (form.runs.trim()) options.runs = integer('試驗次數', form.runs)
      return options
    }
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

/** The form filled in with a recommended design's options. */
export function formFrom(method: string, options: Record<string, unknown>): DesignForm {
  const form = { ...DEFAULTS }
  const text = (name: string, fallback: string) => (name in options ? String(options[name]) : fallback)
  form.replicates = text('replicates', form.replicates)
  if (method in form.center) form.center = { ...form.center, [method]: text('center_points', form.center[method]) }
  if (method === 'D04') form.order = text('order', form.order)
  if (method === 'D05') form.polynomial = text('model', form.polynomial)
  if (method === 'D05' || options.design === 'combined') {
    form.polynomialInteractions = options.interactions !== false
    form.criterion = text('criterion', form.criterion)
    form.runs = text('runs', '')
    form.repeats = text('repeats', form.repeats)
  }
  if (method === 'D06') {
    if (options.design !== 'combined') form.mixture = text('design', form.mixture)
    form.degree = text('degree', form.degree)
    form.total = text('total', form.total)
    form.model = text('model', form.model)
  }
  if (method === 'D07') form.uniformRuns = text('runs', '')
  if (method === 'D08') {
    form.stage = text('stage', form.stage)
    form.surfaceCenter = text('center_points', '')
  }
  if (method === 'D10') {
    form.alpha = text('alpha', form.alpha)
    form.scaling = text('scaling', form.scaling)
    form.fraction = text('fraction', form.fraction)
  }
  return form
}
