import preact from "@preact/preset-vite";
import { defineConfig } from "vite";

// The dashboard page, built into dist/dashboard: static files for the backend to
// serve from its own origin.
export default defineConfig({
  root: "src/dashboard",
  base: "./",
  plugins: [preact()],
  build: { outDir: "../../dist/dashboard", emptyOutDir: true, target: "es2022" },
});
