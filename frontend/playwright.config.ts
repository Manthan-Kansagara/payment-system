import { defineConfig } from "@playwright/test";

/* The API, the worker, the demo gateway and the web app must be running. See the README. */
export default defineConfig({
  testDir: "e2e",
  timeout: 45_000,
  expect: { timeout: 8_000 },
  workers: 3,
  fullyParallel: true,
  reporter: "list",
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:5174",
    channel: process.env.CI ? undefined : "chrome",
    trace: "retain-on-failure",
  },
});
