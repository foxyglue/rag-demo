import { fileURLToPath } from 'node:url'
import { defineConfig, mergeConfig } from 'vite'
import base from '../vite.config'

export default defineConfig((config) => mergeConfig(base(config), {
  define: {
    'import.meta.env.VITE_FIREBASE_API_KEY': '""',
    'import.meta.env.VITE_FIREBASE_AUTH_DOMAIN': '""',
    'import.meta.env.VITE_FIREBASE_PROJECT_ID': '""',
    'import.meta.env.VITE_FIREBASE_APP_ID': '""',
  },
  resolve: {
    alias: [{
      find: /^@\/auth\/firebase$/,
      replacement: fileURLToPath(new URL('./firebase-double.ts', import.meta.url)),
    }],
  },
  server: {
    port: 5174,
    proxy: {
      '/healthz': 'http://127.0.0.1:8016',
      '/api/v1/': 'http://127.0.0.1:8016',
    },
  },
}))
