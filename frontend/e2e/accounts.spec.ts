import { App, expect, SLAG, test, WB } from './app'

const FIRST = 'first password 1'
const OWN = 'my own password 2'

test('a viewer can read a project but not change it', async ({ app, browser }) => {
  const { project, design, analysis } = await app.analysed(WB, SLAG)
  await app.api('users', { username: 'chen', display_name: '陳品管', password: FIRST })
  await app.open(`projects/${project}`)
  await app.field('成員帳號').fill('chen')
  await app.field('角色', app.card('專案成員')).last().selectOption('viewer')
  await app.button('加入').click()
  await expect(app.page.getByLabel('陳品管的角色')).toBeVisible()

  const context = await browser.newContext({ storageState: { cookies: [], origins: [] } })
  const chen = new App(await context.newPage())
  await chen.page.goto('/')
  await chen.signIn('chen', FIRST)
  // The first password was chosen by someone else, so it has to be changed.
  await chen.field('目前的密碼').fill(FIRST)
  await chen.field('新密碼').fill(OWN)
  await chen.field('再輸入一次新密碼').fill(OWN)
  await chen.button('變更密碼').click()
  await expect(chen.page.getByRole('heading', { name: '研究專案' })).toBeVisible()

  await chen.open(`projects/${project}`)
  await expect(chen.page.getByText('水膠比').first()).toBeVisible()
  await expect(chen.button('新增因子')).toHaveCount(0)
  await expect(chen.page.locator('main').getByRole('button')).toHaveCount(0)
  await expect(chen.page.getByRole('link', { name: '產生新設計' })).toHaveCount(0)
  await chen.open(`designs/${design}/data`)
  await expect(chen.page.getByText('查看數據')).toBeVisible()
  await expect(chen.button('在網頁填寫')).toHaveCount(0)
  await chen.open(`analysis/${analysis}`)
  await expect(chen.card('結果解讀')).toBeVisible()

  await chen.button('登出').click()
  await expect(chen.field('密碼')).toBeVisible()
  await context.close()
})
