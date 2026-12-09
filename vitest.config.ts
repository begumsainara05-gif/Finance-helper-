import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    include: ["tests/frontend/**/*.test.{ts,tsx}"],
    environment: "jsdom",
    setupFiles: "./tests/frontend/setup.ts",
    clearMocks: true,
    restoreMocks: true
  }
});
