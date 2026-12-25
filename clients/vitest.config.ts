import preact from "@preact/preset-vite";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [preact()],
  test: {
    environment: "happy-dom",
    // A window without the live draft's side columns, which start at 1000 px (ui/Rails.tsx).
    environmentOptions: { happyDOM: { width: 960 } },
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
    // Nothing in these tests waits on real time; a test that takes seconds is stuck.
    testTimeout: 10_000,
    hookTimeout: 10_000,
    teardownTimeout: 5_000,
    restoreMocks: true,
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // Glue that only runs inside a browser extension or the demo page; their
      // logic lives in the files next to them, which are covered.
      exclude: [
        "src/core/api.gen.ts",
        "src/extension/background.ts",
        "src/extension/content.ts",
        "src/extension/espn-content.ts",
        "src/extension/espn-tap-main.ts",
        "src/extension/sleeper-tap-main.ts",
        "src/extension/options.ts",
        "src/demo/main.tsx",
        "src/dashboard/main.tsx",
        "src/stats/main.tsx",
      ],
      thresholds: { lines: 90, functions: 90, statements: 90, branches: 80 },
    },
  },
});
