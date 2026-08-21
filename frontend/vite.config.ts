import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

/**
 * The frontend has no `.env` of its own.
 *
 * `envDir: '..'` points Vite at the repository-root `.env` — the same file the
 * API, Celery, and Compose read. Vite still only exposes variables prefixed
 * `VITE_` to browser code, so the API keys sitting in that file stay on the
 * server side.
 *
 * The dev server proxies the API paths, which means browser code can use
 * relative URLs and never meets CORS. `nginx.conf` does the same job in the
 * container image, so the same build works in both places.
 */
const API_PATHS = ['/chat', '/health', '/tasks']

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '..', '')
  const target = `http://localhost:${env.APP_PORT || '8000'}`

  return {
    plugins: [react()],
    envDir: '..',
    server: {
      port: Number(env.FRONTEND_PORT || 5173),
      proxy: Object.fromEntries(
        API_PATHS.map((path) => [path, { target, changeOrigin: true }]),
      ),
    },
    build: { outDir: 'dist', sourcemap: true },
  }
})
