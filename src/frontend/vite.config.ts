import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// O build vai para app/static, servido pelo FastAPI em /static. O app não precisa de Node no Databricks.
export default defineConfig({
  plugins: [react()],
  base: '/static/',
  build: { outDir: '../app/static', emptyOutDir: true, chunkSizeWarningLimit: 1500 },
  server: { proxy: { '/api': 'http://localhost:8765' } },
})
