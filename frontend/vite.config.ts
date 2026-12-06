import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Geliştirmede /api isteklerini FastAPI'ye (8000) yönlendirir; CORS derdi olmaz.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
