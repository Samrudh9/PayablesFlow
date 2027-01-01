import { defineConfig, devices } from '@playwright/test'

const backendPort = process.env.E2E_BACKEND_PORT ?? '8000'
const frontendPort = process.env.E2E_FRONTEND_PORT ?? '5173'
const backendUrl = `http://localhost:${backendPort}`
const frontendUrl = `http://127.0.0.1:${frontendPort}`
const e2eDatabase = process.env.E2E_DATABASE_PATH ?? '/tmp/payablesflow-e2e.db'

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  use: {
    baseURL: frontendUrl,
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command: `bash -c "rm -f ${e2eDatabase} && cd ../backend && MCP_BEARER_TOKEN=e2e-token SESSION_SECRET=e2e-session-secret-0123456789abcdef DEMO_USER_EMAIL=e2e@payablesflow.test DEMO_USER_PASSWORD=e2e-password COOKIE_SECURE=true COOKIE_SAMESITE=none DATABASE_URL=sqlite:///${e2eDatabase} CORS_ORIGINS=${frontendUrl} uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port ${backendPort} --log-level warning"`,
      url: `${backendUrl}/api/health`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${frontendPort} --strictPort --bypass-lock`,
      env: { VITE_API_BASE_URL: backendUrl },
      url: frontendUrl,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
