import preact from "@preact/preset-vite";
import { defaultExclude, defineConfig } from "vitest/config";

/** These draw pages with Vite's own runner, which fails inside the shared test windows below
 * (its native part doesn't take another window's regular expressions). */
const DRAWN_BY_VITE = [
  "tests/drawn-pages.test.tsx",
  "tests/first-screen.test.tsx",
  "tests/strategies-drawn.test.tsx",
  "tests/try-drawn.test.tsx",
];
/** ESLint finds its parser from the file's own address, which fails there too. */
const RUNS_ESLINT = "tests/function-size.test.ts";
/** Draws every picture the app ships, a pixel at a time. In a shared test window each look
 * at a global costs many times more: 28 s for the file against 7 s here, and one test of it
 * ran past its ten seconds on a busy machine (12-28). */
const DRAWS_PICTURES = "tests/app-head.test.ts";

export default defineConfig({
  plugins: [preact()],
  test: {
    environment: "happy-dom",
    // A window without the live draft's side columns, which start at 1000 px (ui/Rails.tsx).
    environmentOptions: { happyDOM: { width: 960 } },
    // One browser stand-in per worker, not one per file (#2342): each file still has a window
    // of its own. Child processes rather than threads, so a test can set its time zone.
    projects: [
      {
        extends: true,
        test: {
          name: "shared",
          pool: "vmForks",
          vmMemoryLimit: "1GB",
          include: ["tests/**/*.test.{ts,tsx}"],
          exclude: [...defaultExclude, ...DRAWN_BY_VITE, RUNS_ESLINT, DRAWS_PICTURES],
          // Loaded anew for each file: kept, it holds on to the first file's window.
          server: { deps: { inline: [/@testing-library/] } },
        },
      },
      {
        extends: true,
        test: {
          name: "own",
          pool: "forks",
          include: [...DRAWN_BY_VITE, RUNS_ESLINT, DRAWS_PICTURES],
        },
      },
    ],
    setupFiles: ["tests/setup.ts"],
    // Nothing in these tests waits on real time; a test that takes seconds is stuck.
    testTimeout: 10_000,
    hookTimeout: 10_000,
    teardownTimeout: 5_000,
    restoreMocks: true,
    // On GitHub a passing run lists no file: the log stays short, and a failure is not
    // buried. What a test writes (a warning from Preact) is still shown.
    reporters: process.env.CI ? ["dot", "github-actions"] : ["default"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // The table has a row for nearly every file, so on GitHub only the four totals.
      reporter: [process.env.CI ? "text-summary" : "text", "html", "clover", "json"],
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
