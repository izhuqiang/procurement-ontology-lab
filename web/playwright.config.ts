import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../", import.meta.url));
const web = "http://127.0.0.1:15173",
  api = "http://127.0.0.1:18000";
if (!process.env.FULFILLMENT_E2E_DIR)
  process.env.FULFILLMENT_E2E_DIR = mkdtempSync(
    join(tmpdir(), "fulfillment-browser-"),
  );
process.env.FULFILLMENT_DB_PATH = resolve(
  process.env.FULFILLMENT_E2E_DIR,
  "browser.sqlite3",
);
process.env.FULFILLMENT_WEB_ORIGIN = web;
process.env.FULFILLMENT_API = api;
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 90000,
  use: { baseURL: web, trace: "retain-on-failure" },
  webServer: [
    {
      command:
        "uv run --project backend fulfillment migrate && uv run --project backend fulfillment init-demo && uv run --project backend uvicorn fulfillment.main:app --host 127.0.0.1 --port 18000",
      cwd: root,
      url: api + "/health/ready",
      timeout: 90000,
    },
    {
      command: "npm run dev -- --port 15173",
      cwd: join(root, "web"),
      url: web,
      timeout: 60000,
    },
  ],
});
