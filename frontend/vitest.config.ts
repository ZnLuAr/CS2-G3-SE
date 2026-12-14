import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [vue()],
  test: {
    environment: 'jsdom',
    include: ['tests/unit/**/*.test.ts'],
    restoreMocks: true,
    clearMocks: true,
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    // 测试固定在 UTC+8 运行：日期断言按这个时区写，不随运行机器的时区变化（浏览器测试见 playwright.config.ts 的 timezoneId）。
    env: { TZ: 'Asia/Shanghai' },
  },
})
