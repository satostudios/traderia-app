import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': { target: 'https://localhost', secure: false },
      '/auth': { target: 'https://localhost', secure: false },
      '/health': { target: 'https://localhost', secure: false },
      '/run-now': { target: 'https://localhost', secure: false },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.js'],
    testMatch: ['**/__tests__/**/*.{js,jsx}', '**/*.{test,spec}.{js,jsx}'],
  },
})
