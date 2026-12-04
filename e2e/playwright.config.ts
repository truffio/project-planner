import { defineConfig } from '@playwright/test'

// Browser user-story tests for `planner view` (T19, #148).
//
//   npm run e2e         everything except the 10,000-task perf specs
//   npm run e2e:perf    only the specs tagged @perf (generates a 10k folder once; run alone, one worker)
//
// Needs: the viewer built into src/project_planner/service/static/ (python tools/build_viewer.py),
// Python with project_planner importable (PLANNER_PYTHON, default `python`), Git, and Chrome
// (Playwright's `channel: 'chrome'`; set PW_CHANNEL= to use a downloaded Chromium instead).
const channel = process.env.PW_CHANNEL === undefined ? 'chrome' : process.env.PW_CHANNEL || undefined

export default defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  snapshotPathTemplate: '{testDir}/__screenshots__/{testFileName}/{arg}{ext}',
  timeout: 60_000,
  expect: {
    timeout: 10_000,
    toHaveScreenshot: { maxDiffPixelRatio: 0.002, animations: 'disabled', caret: 'hide' },
  },
  fullyParallel: false, // tests in one file share nothing but run in order; files run in parallel
  workers: process.env.CI ? 2 : 4,
  retries: 0, // no blind retries: a failing test is a finding
  reporter: [['list'], ['html', { open: 'never', outputFolder: './playwright-report' }]],
  use: {
    ...(channel ? { channel } : {}),
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    locale: 'en-GB',
    timezoneId: 'UTC',
    colorScheme: 'light',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
