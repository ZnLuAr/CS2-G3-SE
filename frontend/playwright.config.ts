import { defineConfig, devices } from '@playwright/test'

// 本地健康检查直连 Vite，避免系统代理把尚未启动的服务误判为可访问。
process.env.NO_PROXY = [process.env.NO_PROXY, 'localhost', '127.0.0.1'].filter(Boolean).join(',')

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: 'list',
  // 浏览器上下文固定在 UTC+8 时区（单元测试见 vitest.config.ts 的 test.env.TZ）：日期断言按这个时区写，不随运行机器的时区变化。
  use: { baseURL: 'http://127.0.0.1:5173', trace: 'retain-on-failure', timezoneId: 'Asia/Shanghai' },
  projects: [{
    name: 'chromium',
    use: {
      ...devices['Desktop Chrome'],
      ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}),
    },
  }],
  webServer: {
    command: 'npm run dev',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
})
