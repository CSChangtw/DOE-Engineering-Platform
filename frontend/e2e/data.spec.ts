import { execFileSync } from 'node:child_process'
import { expect, SLAG, test, WB } from './app'

test('type in data, keep the draft, save and correct', async ({ app, page }) => {
  const design = await app.design(await app.project(WB, SLAG), 'ccd')
  await app.open(`designs/${design}/data`)
  await app.field('每拌次的試體數').selectOption('2')
  await app.button('在網頁填寫').click()
  await app.field('量測項目').fill('抗壓強度')
  const cell = page.getByLabel('試驗 1 拌次 B1 試體 S1', { exact: true })
  await cell.fill('41x')
  await app.button('保存 1 筆數據').click()
  await expect(page.getByRole('alert')).toContainText('「41x」不是數值')

  await cell.fill('41.5')
  await page.reload()
  await expect(cell).toHaveValue('41.5')
  await app.button('保存 1 筆數據').click()
  await expect(page.getByRole('status')).toContainText('已保存 1 筆')

  await page.getByText('查看與更正數據').click()
  await app.button('更正').click()
  await app.field('更正後的值').fill('45.1')
  await page.getByLabel('原因').last().fill('抄寫錯誤')
  await app.button('保存更正').click()
  // The first value stays on record next to its correction.
  await expect(page.getByRole('row', { name: /41\.5.*已被更正/ })).toBeVisible()
  await expect(page.getByRole('row', { name: /45\.1.*抄寫錯誤/ })).toBeVisible()
})

test('fill in the worksheet and upload it', async ({ app, page }, info) => {
  const design = await app.design(await app.project(WB, SLAG), 'ccd')
  await app.open(`designs/${design}/data`)
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: '下載 Excel 表單' }).click()
  const files = ['form', 'good', 'bad'].map((name) => info.outputPath(`${name}.xlsx`))
  await (await download).saveAs(files[0])
  execFileSync(process.env.PYTHON ?? 'python', ['e2e/fill_worksheet.py', ...files])

  await page.locator('input[type=file]').setInputFiles(files[2])
  await expect(page.getByRole('alert')).toContainText('第 2 列')
  await page.locator('input[type=file]').setInputFiles(files[1])
  await expect(page.getByRole('status')).toContainText('已讀取 39 筆')
  await app.field('量測項目').fill('抗壓強度')
  await app.button('保存 39 筆數據').click()
  await expect(page.getByRole('heading', { name: '抗壓強度（28 天）' })).toBeVisible()
  await expect(page.getByText('已完成 13／13 個試驗組合')).toBeVisible()
})
