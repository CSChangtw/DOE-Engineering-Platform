import { statSync } from 'node:fs'
import { expect, SLAG, strength, test, WB } from './app'

test('run an analysis and read its result', async ({ app, page }) => {
  const design = await app.design(await app.project(WB, SLAG), 'ccd')
  await app.measure(design, strength)
  await app.open(`designs/${design}/analysis`)
  await expect(app.field('模型')).toHaveValue('quadratic')
  await app.button('執行分析').click()
  await expect(page).toHaveURL(/analysis\/ANL-/)

  await expect(app.card('結果解讀')).toContainText('模型可用')
  await expect(app.card('結果解讀')).toContainText('先升後降')
  await expect(app.card('駐點分析')).toContainText('最大值')
  await expect(app.card('變異數分析（ANOVA）').getByRole('row', { name: /^模型/ })).toContainText('顯著')
  // Effects, surface and three diagnostic charts, all really drawn.
  const drawn = page.locator('[role=img]').filter({ has: page.locator('.points path, .contourlayer path, .heatmaplayer image') })
  await expect(drawn).toHaveCount(5)
})

test('a first-order design leads to the path of improvement', async ({ app, page }) => {
  const design = await app.design(await app.project(WB, SLAG), 'rsm', { stage: 'first_order' })
  await app.measure(design, (mix, i) => 70 - 60 * mix['水膠比'] + 0.2 * mix['爐石粉'] + (i % 3) * 0.2)
  await app.open(`designs/${design}/analysis`)
  await expect(app.field('模型')).toHaveValue('linear')
  await app.button('執行分析').click()
  await expect(app.card('改善方向（最陡路徑）')).toContainText('外插')
})

test('optimise, try a mix and confirm it', async ({ app, page }) => {
  const { design } = await app.analysed(WB, SLAG)
  await app.open(`designs/${design}/optimize`)
  await app.button('新增項目').click()
  const [first, second] = [1, 2].map((n) => page.getByRole('group', { name: `項目 ${n}` }))
  await app.field('最低可接受', first).fill('90')
  await app.field('達到即滿意', first).fill('95')
  await app.field('名稱', second).fill('成本')
  await app.field('公式', second).fill('165 / [膠比]')
  await app.field('達到即滿意', second).fill('300')
  await app.field('最高可接受', second).fill('600')
  const search = app.button('尋找最佳配比')
  await search.click()
  await expect(page.getByRole('alert')).toContainText('膠比')
  await app.field('公式', second).fill('165 / [水膠比]')
  await search.click()
  await expect(page.getByRole('alert')).toContainText('找不到同時符合')
  await app.field('最低可接受', first).fill('45')
  await app.field('達到即滿意', first).fill('56')
  await search.click()
  await expect(page.getByRole('heading', { name: '最佳化結果' })).toBeVisible()

  await app.button('試算').click()
  await app.button('以此配比建立確認試驗').click()
  await expect(page.getByRole('heading', { name: '確認試驗', exact: true })).toBeVisible()
  // textContent, because the list is folded away
  const planned = (await page.locator('details li').first().textContent())!
  const predicted = Number(planned.match(/：([\d.]+)/)![1])
  const cells = page.getByLabel(/^拌次 B\d 試體 S\d$/)
  const count = await cells.count()
  for (let i = 0; i < count; i++) await cells.nth(i).fill((predicted + ((i % 3) - 1) * 0.2).toFixed(2))
  await app.button(`保存 ${count} 筆數據`).click()
  await expect(page.getByText('確認通過').first()).toBeVisible()
})

test('make and download a report', async ({ app, page }) => {
  const { design } = await app.analysed(WB, SLAG)
  await app.open(`designs/${design}/report`)
  await app.button('產生報告').click()
  await expect(page.getByText(/已產生 RPT-/)).toBeVisible({ timeout: 30_000 })
  for (const kind of ['Word', 'PDF']) {
    const download = page.waitForEvent('download')
    await page.getByRole('link', { name: new RegExp(`^下載 RPT-\\d+ ${kind}$`) }).click()
    expect(statSync(await (await download).path()).size).toBeGreaterThan(10_000)
  }
})

test('every page fits a phone', async ({ app, page }) => {
  const { project, design, analysis } = await app.analysed(WB, SLAG)
  await page.setViewportSize({ width: 390, height: 844 })
  const pages = {
    '': '專案列表',
    [`projects/${project}`]: '專案成員',
    [`projects/${project}/new-design`]: '1. 選擇因子',
    [`designs/${design}`]: '試驗組合',
    [`designs/${design}/data`]: '輸入數據',
    [`designs/${design}/analysis`]: '執行分析',
    [`designs/${design}/optimize`]: '尋找最佳配比',
    [`designs/${design}/report`]: '產生報告',
    [`analysis/${analysis}`]: '迴歸係數',
  }
  for (const [path, text] of Object.entries(pages)) {
    await app.open(path)
    await expect(page.locator('main').getByText(text).first()).toBeVisible()
    await app.expectNoSidewaysScroll()
  }
})

test('a screening design with center points can be analysed as offered', async ({ app, page }) => {
  const names = ['A', 'B', 'C', 'D']
  const project = await app.project(...names.map((name) => ({ name, low: 0, high: 1 })))
  const design = await app.design(project, 'D02', { center_points: 3 })
  await app.measure(design, (mix, i) => 30 + 5 * mix['A'] - 2 * mix['B'] + (((i * 5) % 7) - 3) * 0.1)
  await app.open(`designs/${design}/analysis`)
  await expect(app.field('模型')).toHaveValue('linear')
  await app.button('執行分析').click()
  await expect(page.getByRole('heading', { name: '變異數分析（ANOVA）' })).toBeVisible()
})
