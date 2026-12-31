import { defineConfig } from "@playwright/test";

const WEB_PORT = Number(process.env.APEX_E2E_WEB_PORT ?? "13010");

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: {
    timeout: 15_000,
  },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    headless: true,
    acceptDownloads: true,
    screenshot: "only-on-failure",
    trace: "off",
  },
});
