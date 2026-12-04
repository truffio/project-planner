import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

// The Python service serves the built viewer from src/project_planner/service/static/.
// Relative asset paths (base './') let it be mounted at any prefix.
const apiTarget = process.env.VITE_API_TARGET ?? `http://127.0.0.1:${process.env.MOCK_PORT ?? '5180'}`

export default defineConfig({
  base: './',
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  build: {
    outDir: '../src/project_planner/service/static',
    emptyOutDir: true,
    target: 'es2022',
  },
  server: {
    // `npm run dev` talks to a running service (VITE_API_TARGET) or the mock server (npm run dev:mock).
    proxy: { '/api': { target: apiTarget, changeOrigin: false } },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.ts', 'mock/**/*.test.mjs'],
    globals: false,
  },
})
