import preact from "@preact/preset-vite";
import { defineConfig } from "vite";

// The demo page: the panel over a stand-in draft page, fed by a made-up draft.
// `npm run dev` serves it; `npm run build:demo` builds it into dist/demo, which is
// what the browser test (tests/e2e) opens.
export default defineConfig({
  root: "src/demo",
  base: "./",
  plugins: [preact()],
  build: { outDir: "../../dist/demo", emptyOutDir: true },
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
});
