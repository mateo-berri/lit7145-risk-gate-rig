import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: ["**/*.spec.ts", "**/*.setup.ts"],
  testIgnore: ["**/*.test.*", "**/integrationCritical/**", "oidc/**", "controlPlane/**"],
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
