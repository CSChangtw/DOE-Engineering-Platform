import { expect, test } from './app'

test('the assistant plans a study and only confirmed proposals are carried out', async ({ app, page }) => {
  const project = await app.project()
  await app.open(`projects/${project}`)
  await page.getByRole('link', { name: '詢問 AI 助理' }).click()
  await expect(page.getByText('會傳送到外部 AI 服務')).toBeVisible()
  await app.field('想做什麼研究，或想了解什麼？').fill('請幫我規劃爐石粉混凝土的試驗')
  await app.button('送出').click()

  await expect(page.getByText('請確認這兩個因子。')).toBeVisible()
  await expect(page.getByText('讀取專案的因子、限制與設計清單')).toBeVisible()
  await expect(page.getByLabel('提案')).toContainText('水膠比（0.35 至 0.5）')
  expect(await app.api(`projects/${project}/factors`)).toEqual([])
  await app.button('確認並執行').click()

  await expect(page.getByText('結論')).toBeVisible()
  expect(await app.api(`projects/${project}/factors`)).toHaveLength(2)
  await expect(page.locator('.answer table')).toContainText('試驗次數')
  await expect(page.locator('.answer a, .answer img')).toHaveCount(0)
  await expect(page.getByLabel('提案').last()).toContainText('13 次試驗')
  await page.setViewportSize({ width: 390, height: 800 })
  await app.expectNoSidewaysScroll()
  await app.button('確認並執行').click()
  await expect(page.getByText('設計已建立')).toBeVisible()
  await page.getByRole('link', { name: /開啟 DSN-/ }).click()
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

  await app.open(`projects/${project}/assistant`)
  await expect(app.card('對話紀錄')).toContainText('請幫我規劃爐石粉混凝土的試驗')
})

test('a failed answer is explained and can be retried', async ({ app, page }) => {
  const project = await app.project()
  await app.open(`projects/${project}/assistant`)
  await app.field('想做什麼研究，或想了解什麼？').fill('你好')
  await app.button('送出').click()
  await expect(page.getByRole('alert')).toContainText('測試用的錯誤')
  await app.button('重試').click()
  await expect(page.getByRole('alert')).toContainText('測試用的錯誤')
  await expect(app.button('送出')).toBeDisabled()
  await app.field('訊息').fill('請規劃')
  await app.button('送出').click()
  await expect(page.getByLabel('提案')).toContainText('待您確認')
  await app.button('不採用').click()
  await expect(page.getByLabel('提案')).toContainText('不採用')
  expect(await app.api(`projects/${project}/factors`)).toEqual([])
})

test('waiting for an answer survives a lost connection', async ({ app, page }) => {
  const project = await app.project()
  const { task_id } = await app.api('agent/tasks', { project_id: project, message: '請規劃' })
  await expect.poll(async () => (await app.api(`agent/tasks/${task_id}`)).status).toBe('idle')
  let calls = 0
  await page.route(`**/api/v1/agent/tasks/${task_id}`, async (route) => {
    calls++
    if (calls === 2) return route.abort()
    const response = await route.fetch()
    const task = await response.json()
    await route.fulfill({ response, json: calls === 1 ? { ...task, status: 'running', entries: [] } : task })
  })
  await app.open(`assistant/${task_id}`)
  await expect(page.getByText('AI 助理處理中')).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('無法連線到伺服器')
  await expect(page.getByLabel('提案')).toContainText('待您確認')
  await expect(page.getByRole('alert')).toHaveCount(0)
})
