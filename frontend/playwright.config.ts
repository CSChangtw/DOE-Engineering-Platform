import { defineConfig, devices } from '@playwright/test'

// Its own ports and an empty temporary database, so a running installation is never touched.
const API = 8765
const WEB = 5273
const python = process.env.PYTHON ?? 'python'

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  workers: process.env.CI ? 2 : undefined,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['github'], ['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://127.0.0.1:${WEB}`,
    locale: 'zh-TW',
    timezoneId: 'Asia/Taipei',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'sign-in', testMatch: 'sign-in.setup.ts' },
    { name: 'app', testMatch: '*.spec.ts', dependencies: ['sign-in'], use: { storageState: 'test-results/admin.json' } },
  ],
  webServer: [
    {
      command: `${python} ../frontend/e2e/serve_backend.py ${API}`,
      cwd: '../backend',
      url: `http://127.0.0.1:${API}/api/v1/health`,
      timeout: 60_000,
    },
    {
      command: `npx vite preview --host 127.0.0.1 --port ${WEB} --strictPort`,
      env: { API_TARGET: `http://127.0.0.1:${API}` },
      url: `http://127.0.0.1:${WEB}`,
    },
  ],
})
