import { fileURLToPath } from 'node:url'
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  workers: 1,
  outputDir: '../.cache/phase6-playwright',
  use: {
    baseURL: 'http://127.0.0.1:5174',
    channel: process.env.PLAYWRIGHT_CHANNEL,
    browserName: 'chromium',
  },
  webServer: [
    {
      command: 'uv run --locked --no-sync python -m uvicorn --app-dir tests phase6_browser_api:create --factory --host 127.0.0.1 --port 8016 --no-access-log',
      cwd: fileURLToPath(new URL('..', import.meta.url)),
      url: 'http://127.0.0.1:8016/healthz',
    },
    {
      command: 'node node_modules/vite/bin/vite.js --config e2e/vite.config.ts',
      url: 'http://127.0.0.1:5174/healthz',
    },
  ],
})
