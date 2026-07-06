import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

function requiredPort(env: Record<string, string>, name: 'FRONTEND_PORT' | 'BACKEND_PORT') {
  const port = Number(env[name])
  if (!port || port < 1 || port > 65535) {
    throw new Error(`${name} must be provided by .env.development`)
  }
  return port
}

export default defineConfig(() => {
  const env = loadEnv('development', '..', '')
  const frontendPort = requiredPort(env, 'FRONTEND_PORT')
  const backendPort = requiredPort(env, 'BACKEND_PORT')
  const backendHost = env.BACKEND_HOST === '0.0.0.0' ? '127.0.0.1' : env.BACKEND_HOST

  return {
    envDir: '..',
    plugins: [vue()],
    build: {
      chunkSizeWarningLimit: 600,
      rollupOptions: {
        output: {
          manualChunks: {
            vue: ['vue', 'vue-router'],
            charts: ['echarts'],
          },
        },
      },
    },
    server: {
      host: env.FRONTEND_HOST,
      port: frontendPort,
      strictPort: true,
      proxy: {
        '/api': `http://${backendHost}:${backendPort}`,
      },
    },
  }
})
