import { resolve } from "node:path";

import preact from "@preact/preset-vite";
import { defineConfig } from "vite";

// The dashboard page, built into dist/dashboard: static files for the backend to
// serve from its own origin. Three pages: the draft panel (index.html, at /app/), the
// stats page (stats/index.html, at /app/stats/) and the privacy notice
// (privacy/index.html, at /app/privacy/, no script: anyone may be sent its link).
const root = resolve(import.meta.dirname, "src/dashboard");

export default defineConfig({
  root,
  base: "./",
  plugins: [preact()],
  build: {
    outDir: "../../dist/dashboard",
    emptyOutDir: true,
    target: "es2022",
    rolldownOptions: {
      input: {
        main: resolve(root, "index.html"),
        stats: resolve(root, "stats/index.html"),
        privacy: resolve(root, "privacy/index.html"),
      },
    },
  },
});
