import { defineConfig, devices } from "@playwright/test";

/**
 * E2E runs against an isolated stack: database `<POSTGRES_DB>_e2e`, Django on
 * :8011 and Vite on :5184, created fresh by e2e/setup-db.sh. The developer's
 * own database and servers are never touched.
 */
const API_PORT = 8011;
const WEB_PORT = 5184;
// Always start fresh servers so every run sees a freshly seeded database.
const reuse = false;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 30_000,
  expect: { timeout: 7_000 },
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  globalSetup: "./e2e/global-setup.ts",
  webServer: [
    {
      command: `bash ./e2e/run-backend.sh ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/api/v1/health/`,
      reuseExistingServer: reuse,
      timeout: 120_000,
    },
    {
      command: `npx vite --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}/`,
      env: { VITE_API_PROXY_TARGET: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: reuse,
      timeout: 60_000,
    },
  ],
});
