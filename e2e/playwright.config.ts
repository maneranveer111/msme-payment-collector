import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  retries: 0,
  timeout: 120_000,
  globalTimeout: 900_000,
  expect: {
    timeout: 15_000,
  },
  reporter: [
    ["list"],
    ["json", { outputFile: "test-results/results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:5173",
    actionTimeout: 15_000,
    serviceWorkers: "block",
    trace: "off",
  },
  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium" },
    },
  ],
  webServer: [
    {
      command: "..\\backend\\.venv\\Scripts\\python.exe ..\\scripts\\e2e_backend.py",
      url: "http://127.0.0.1:8001/health/db",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "cd ..\\frontend && npx vite preview --host 127.0.0.1 --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
