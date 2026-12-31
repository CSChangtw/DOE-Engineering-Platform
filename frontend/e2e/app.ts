import { expect, test as base, type Locator, type Page } from '@playwright/test'

export const ADMIN = { username: 'boss', password: 'correct horse 42' }
export type Mix = Record<string, number>
type Factor = { name: string; type?: string; unit?: string; low?: number; high?: number; levels?: (string | number)[] }

export const WB: Factor = { name: '水膠比', low: 0.35, high: 0.5 }
export const SLAG: Factor = { name: '爐石粉', unit: '%', low: 20, high: 60 }
export const SP: Factor = { name: '強塑劑', low: 2, high: 8 }

/** A made-up strength with its top inside the range, plus a small repeatable error. */
export const strength = (mix: Mix, i: number) =>
  55 - 900 * (mix['水膠比'] - 0.42) ** 2 - 0.02 * (mix['爐石粉'] - 38) ** 2 + (((i * 5) % 7) - 3) * 0.3

export class App {
  constructor(readonly page: Page) {}

  /** The input of the field with exactly this label. */
  field(label: string, within: Page | Locator = this.page) {
    return within
      .locator('label.field', { has: this.page.getByText(label, { exact: true }) })
      .locator('input, select, textarea')
  }

  button(name: string | RegExp) {
    return this.page.getByRole('button', typeof name === 'string' ? { name, exact: true } : { name })
  }

  card(title: string) {
    return this.page.locator('section.card', { has: this.page.getByRole('heading', { name: title, exact: true }) })
  }

  open(path: string) {
    return this.page.goto(`/#/${path}`)
  }

  async signIn(username: string, password: string) {
    await this.field('帳號').fill(username)
    await this.field('密碼').fill(password)
    await this.button('登入').click()
  }

  /** Call the API with this page's session, to prepare data that the test is not about. */
  async api(path: string, data?: object) {
    const headers = { 'x-requested-with': 'doe-web' }
    const url = `/api/v1/${path}`
    const response = data
      ? await this.page.request.post(url, { data, headers })
      : await this.page.request.get(url, { headers })
    expect(response.ok(), `${path}: ${await response.text()}`).toBe(true)
    return response.json()
  }

  async project(...factors: Factor[]): Promise<string> {
    const { project_id } = await this.api('projects', { name: test.info().title })
    for (const factor of factors) await this.api(`projects/${project_id}/factors`, factor)
    return project_id
  }

  async design(project_id: string, method: string, design_options = {}): Promise<string> {
    const body = { project_id, method, design_options: { random_seed: 1, ...design_options } }
    return (await this.api('designs', body)).design_id
  }

  async measure(design_id: string, value: (mix: Mix, i: number) => number, response = '抗壓強度', age_days = 28) {
    const { design_matrix } = await this.api(`designs/${design_id}`)
    const rows = design_matrix.map((run: { run_order: number; actual: Mix }, i: number) => ({
      run_order: run.run_order,
      batch: 'B1',
      specimen: 'S1',
      value: Number(value(run.actual, i).toFixed(3)),
    }))
    await this.api('responses/import', { design_id, response, unit: 'MPa', age_days, rows })
  }

  async analysed(...factors: Factor[]) {
    const project = await this.project(...factors)
    const design = await this.design(project, 'ccd')
    await this.measure(design, strength)
    const { analysis_id } = await this.api('analysis', { design_id: design, response: '抗壓強度' })
    return { project, design, analysis: analysis_id as string }
  }

  async expectNoSidewaysScroll() {
    expect(await this.page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  }
}

/** Every test also fails on a script error, or an answer that means the server broke. */
export const test = base.extend<{ app: App }>({
  app: async ({ page }, use) => {
    const problems: string[] = []
    page.on('pageerror', (error) => problems.push(error.message))
    page.on('response', (response) => {
      if (response.status() >= 500) problems.push(`${response.status()} ${response.url()}`)
    })
    page.on('dialog', (dialog) => dialog.accept())
    await use(new App(page))
    expect(problems).toEqual([])
  },
})

export { expect }
