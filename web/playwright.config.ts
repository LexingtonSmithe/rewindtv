import { defineConfig, devices } from '@playwright/test';

// End-to-end tests: `npm run e2e`. Chromium only, headless, against the e2e Vite server (vite.e2e.config.ts), which
// serves e2e/fixtures/public/ in place of the real data. Browsers are installed once: npx playwright install chromium
const PORT = 8766;

export default defineConfig({
  testDir: 'e2e',
  testMatch: '**/*.spec.ts',
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: `http://localhost:${PORT}`,
    locale: 'en-GB',
    timezoneId: 'Europe/London',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npx vite --config vite.e2e.config.ts',
    url: `http://localhost:${PORT}`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
