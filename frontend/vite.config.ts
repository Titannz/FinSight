import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run dev` and `npm run preview` forward API calls to the local server started with
// services/api/start.sh, so the browser stays on one origin (no CORS needed).
// Override the target with FINSIGHT_API_PROXY_TARGET=http://host:port in the shell.
const apiTarget = process.env.FINSIGHT_API_PROXY_TARGET ?? 'http://127.0.0.1:8000'
const proxy = {
  '/v1': { target: apiTarget, changeOrigin: true },
  '/healthz': { target: apiTarget, changeOrigin: true },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy },
  preview: { proxy },
})
