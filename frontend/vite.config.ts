import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  return {
    // 统一路径前缀：资源地址、路由 base 与 API 回退基址共用这一个构建变量，
    // 经容器构建参数 VITE_BASE 注入，默认站点根路径。
    base: env.VITE_BASE || '/',
    plugins: [vue()],
    server: {
      port: 5173,
      strictPort: true,
      proxy: { '/api': { target: env.API_PROXY_TARGET || 'http://127.0.0.1:8000', changeOrigin: true } },
    },
    preview: { port: 4173, strictPort: true },
  }
})
