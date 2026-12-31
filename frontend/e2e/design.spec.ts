import { expect, SLAG, SP, test, WB } from './app'

test('create a project, its factors and a design', async ({ app, page }) => {
  await app.open('')
  await app.field('專案名稱').fill('爐石粉混凝土')
  await app.button('建立專案').click()
  const add = async (values: Record<string, string>) => {
    for (const [label, value] of Object.entries(values)) await app.field(label).fill(value)
    await app.button('新增因子').click()
  }
  await add({ 因子名稱: '水膠比', 低水準: '0.5', 高水準: '0.35' })
  await expect(page.getByRole('alert')).toContainText('水準範圍')
  await add({ 因子名稱: '水膠比', 低水準: '0.35', 高水準: '0.5' })
  await expect(page.locator('.list strong', { hasText: '水膠比' })).toBeVisible()
  await add({ 因子名稱: '爐石粉', '單位（選填）': '%', 低水準: '20', 高水準: '60' })
  await expect(page.locator('.list strong', { hasText: '爐石粉' })).toBeVisible()

  await page.getByRole('link', { name: '產生新設計' }).click()
  await app.button('預覽設計').click()
  await expect(page.getByRole('heading', { name: '3. 確認設計：共 13 次試驗' })).toBeVisible()
  const previewed = await page.locator('tbody tr').allInnerTexts()
  await app.button('確認並保存設計').click()
  await expect(page).toHaveURL(/designs\/DSN-/)
  await expect(page.locator('tbody tr')).toHaveCount(13)
  // What is saved is exactly what was previewed, in the same random order.
  expect(await page.locator('tbody tr').allInnerTexts()).toEqual(previewed)
})

for (const [method, runs] of Object.entries({ D01: 8, D02: 4, D03: 4, D04: 17, D05: 16, D07: 9, D08: 12, D09: 15, D10: 19 })) {
  test(`${method} can be previewed`, async ({ app, page }) => {
    await app.open(`projects/${await app.project(WB, SLAG, SP)}/new-design`)
    await app.field('設計方法').selectOption(method)
    await app.button('預覽設計').click()
    await expect(page.getByRole('heading', { name: `共 ${runs} 次試驗` })).toBeVisible()
  })
}

test('a mixture adds up to its total', async ({ app, page }) => {
  const part = (name: string, low: number, high: number) => ({ name, type: 'mixture', low, high })
  const project = await app.project(part('水泥', 40, 100), part('爐石', 0, 60), part('飛灰', 0, 60))
  await app.open(`projects/${project}/new-design`)
  await app.field('配方總量').fill('100')
  await app.button('預覽設計').click()
  await expect(page.getByText('3. 確認設計')).toBeVisible()
  for (const row of await page.locator('tbody tr').all()) {
    const parts = (await row.locator('td').allInnerTexts()).slice(-3).map(Number)
    expect(parts.reduce((sum, x) => sum + x, 0)).toBeCloseTo(100, 2)
  }
})

for (const purpose of ['prediction', 'optimization', 'screening', 'comparison', 'exploration', 'robustness']) {
  test(`recommendations for ${purpose} can be adopted`, async ({ app, page }) => {
    await app.open(`projects/${await app.project(WB, SLAG, SP)}/new-design`)
    await page.getByText('不確定選哪一種？').click()
    await app.field('研究目的').selectOption(purpose)
    await app.button('推薦方法').click()
    await expect(page.locator('.choice').first()).toBeVisible()
    const more = page.getByText(/^其他可行方法/)
    if (await more.isVisible()) await more.click()
    for (const choice of await page.locator('.choice').all()) {
      const head = await choice.locator('.choice-head').innerText()
      await choice.getByRole('button').click()
      const runs = head.match(/(\d+) 次試驗/)![1]
      await expect(page.getByRole('heading', { name: `共 ${runs} 次試驗` })).toBeVisible()
      expect(head).toContain(await app.field('設計方法').locator('option:checked').innerText())
    }
  })
}

test('explains why nothing can be recommended', async ({ app, page }) => {
  await app.open(`projects/${await app.project(WB, SLAG, SP)}/new-design`)
  await page.getByText('不確定選哪一種？').click()
  await app.field('最多試驗次數（選填）').fill('5')
  await app.button('推薦方法').click()
  await expect(page.getByText('沒有方法符合所有條件')).toBeVisible()
  await app.field('最多試驗次數（選填）').fill('很多')
  await app.button('推薦方法').click()
  await expect(page.getByRole('alert')).toContainText('1 到 200 的整數')
})

test('a limit on two factors shapes the design, the surface and the best mix', async ({ app, page }) => {
  const ash = { name: '飛灰', unit: '%', low: 0, high: 30 }
  const project = await app.project(WB, { ...SLAG, low: 0 }, ash)
  await app.open(`projects/${project}`)
  await page.getByText('新增限制').first().click()
  await app.field('爐石粉（%）的倍數').fill('1')
  await app.button('新增限制').click()
  await expect(page.getByRole('alert')).toContainText('至少兩個因子')
  await app.field('飛灰（%）的倍數').fill('1')
  await app.field('限制上限（選填）').fill('60')
  await expect(page.getByText('限制內容：爐石粉 + 飛灰 ≤ 60')).toBeVisible()
  await app.button('新增限制').click()
  await expect(page.locator('.list strong', { hasText: '爐石粉 + 飛灰 ≤ 60' })).toBeVisible()

  await page.getByRole('link', { name: '產生新設計' }).click()
  await expect(page.getByText('設計會遵守這些限制')).toBeVisible()
  await app.button('預覽設計').click()
  await expect(page.getByRole('alert')).toContainText('請改用多項式迴歸設計')
  await app.field('設計方法').selectOption('D05')
  await app.button('預覽設計').click()
  await expect(page.getByText('所有試驗組合都符合限制')).toBeVisible()
  await app.button('確認並保存設計').click()
  await expect(page).toHaveURL(/designs\/DSN-/)
  const design = page.url().match(/DSN-\d+/)![0]
  const { design_matrix } = await app.api(`designs/${design}`)
  for (const { actual } of design_matrix) expect(actual['爐石粉'] + actual['飛灰']).toBeLessThanOrEqual(60)

  await app.measure(design, (mix, i) => 40 + 0.1 * mix['爐石粉'] + 0.2 * mix['飛灰'] - 20 * mix['水膠比'] + (i % 3) * 0.2)
  const { analysis_id } = await app.api('analysis', { design_id: design, response: '抗壓強度' })
  await app.open(`analysis/${analysis_id}`)
  await expect(page.getByText('空白處不符合限制')).toBeVisible()
  await app.open(`designs/${design}/optimize`)
  await expect(page.getByText('搜尋時會遵守因子之間的限制')).toBeVisible()
  await app.field('最低可接受').fill('30')
  await app.field('達到即滿意').fill('60')
  await app.button('尋找最佳配比').click()
  await expect(page.getByText('剛好在限制「爐石粉 + 飛灰 ≤ 60」的界限上')).toBeVisible()
})

test('binder proportions and process factors are studied in one design', async ({ app, page }) => {
  const parts = [
    { name: '水泥', type: 'mixture', unit: '%', low: 40, high: 100 },
    { name: '爐石', type: 'mixture', unit: '%', low: 0, high: 50 },
    { name: '飛灰', type: 'mixture', unit: '%', low: 0, high: 30 },
  ]
  const project = await app.project(WB, ...parts)
  await app.open(`projects/${project}/new-design`)
  await expect(app.field('設計方法')).toHaveValue('D06')
  await expect(app.field('配方設計類型')).toBeHidden()
  await app.field('配方總量').fill('100')
  await app.button('預覽設計').click()
  await expect(page.getByText('（水泥、爐石、飛灰）合計為 100')).toBeVisible()
  await app.button('確認並保存設計').click()
  await expect(page).toHaveURL(/designs\/DSN-/)
  const design = page.url().match(/DSN-\d+/)![0]
  await app.measure(design, (mix, i) =>
    50 - 0.2 * mix['飛灰'] - (60 + 3 * mix['飛灰']) * (mix['水膠比'] - 0.35) + (i % 3) * 0.1)

  await app.open(`designs/${design}/analysis`)
  await page.reload() // the data was entered behind the open page's back
  await expect(app.field('交互作用（含配方與其他因子）')).toHaveValue('all')
  await app.button('執行分析').click()
  await expect(page).toHaveURL(/analysis\/ANL-/)
  await expect(page.getByText('加上其他因子，含交互作用')).toBeVisible()
  await expect(page.getByText('水膠比的影響隨配方不同')).toBeVisible()
  await expect(page.getByRole('cell', { name: '配方×水膠比' })).toBeVisible()
  await app.field('橫軸').selectOption('水膠比')
  await app.field('縱軸').selectOption('飛灰')
  await expect(app.field('補足總量的成分').locator('option')).toHaveText(['水泥', '爐石'])
  await expect(page.locator('.contourlayer path, .heatmaplayer image').first()).toBeAttached()

  await app.open(`designs/${design}/optimize`)
  await app.field('最低可接受').fill('30')
  await app.field('達到即滿意').fill('60')
  await app.button('尋找最佳配比').click()
  await expect(page.getByText('水泥、爐石、飛灰合計必須是 100')).toBeVisible()
  await app.button('試算').click()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a finished experiment is entered from its level numbers', async ({ app, page }) => {
  const project = await app.project(
    { name: '水膠比', levels: [0.24, 0.22, 0.2] },
    { name: '砂率', unit: '%', levels: [32, 34, 36] },
  )
  await app.open(`projects/${project}/new-design`)
  await app.field('設計方法').selectOption('D00')
  await expect(app.field('整組重複次數')).toHaveCount(0)
  await app.field('試驗配比').fill('序號\t水膠比\t砂率/%\n1\t1\t1\n2\t1\t4')
  await page.getByText('填的是水準代號').click()
  await app.button('預覽設計').click()
  await expect(page.getByRole('alert')).toContainText('第 2 組的「砂率」填「4」')
  const pairs = [1, 2, 3].flatMap((a) => [1, 2, 3].map((b) => `${a}\t${b}`))
  await app.field('試驗配比').fill(pairs.join('\n'))
  await app.button('預覽設計').click()
  await expect(page.getByRole('heading', { name: '共 9 次試驗' })).toBeVisible()
  await expect(page.locator('tbody tr').first()).toHaveText(/1登錄的組合0\.2432/)
  await expect(page.locator('tbody tr').last()).toHaveText(/9登錄的組合0\.236/)
  await app.expectNoSidewaysScroll()
  await app.button('確認並保存設計').click()
  await expect(page.getByRole('heading', { name: '登錄的既有試驗' })).toBeVisible()

  const design = page.url().match(/DSN-\d+/)![0]
  // The amount of sand makes no difference, and the lowest two ratios are equally good.
  await app.measure(design, (mix) => (mix['水膠比'] > 0.23 ? 100 : 110))
  await app.open(`designs/${design}/analysis`)
  await page.reload()
  await app.button('計算 S/N 比').click()
  await expect(page).toHaveURL(/signals\/SNR-/)
  await expect(page.getByRole('cell', { name: '0.2、0.22（並列）' })).toBeVisible()
  await expect(page.getByRole('cell', { name: '無差異' })).toBeVisible()
})
