import { ADMIN, expect, test } from './app'

test('sign in', async ({ app, page }) => {
  await page.goto('/')
  await app.signIn(ADMIN.username, 'wrong wrong wrong')
  await expect(page.getByRole('alert')).toBeVisible()
  await app.signIn(ADMIN.username, ADMIN.password)
  await expect(page.getByRole('heading', { name: '研究專案' })).toBeVisible()
  await page.context().storageState({ path: 'test-results/admin.json' })
})
