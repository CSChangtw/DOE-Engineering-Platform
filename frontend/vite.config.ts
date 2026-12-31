import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The browser only talks to this server; API calls are forwarded to the backend.
const proxy = { '/api': process.env.API_TARGET ?? 'http://127.0.0.1:8000' }

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
  build: { chunkSizeWarningLimit: 1900 }, // Plotly is two large, lazily loaded chunks
})
