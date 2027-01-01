import { resolve } from "node:path";

import preact from "@preact/preset-vite";
import { defineConfig } from "vite";

import { appHeadPlugin } from "./scripts/app-head-plugin.mjs";
import { bootGuardPlugin } from "./scripts/boot-guard-plugin.mjs";
import { earlyStartPlugin } from "./scripts/early-start-plugin.mjs";
import { firstScreenPlugin } from "./scripts/first-screen-plugin.mjs";
import { staticPagesPlugin } from "./scripts/static-pages-plugin.mjs";
import { cssCommentsPlugin } from "./scripts/css-comments-plugin.mjs";
import { guidePages } from "./scripts/guide-pages-plugin.mjs";
import { joinFilesPlugin } from "./scripts/join-files-plugin.mjs";
import { fontsPlugin } from "./scripts/fonts-plugin.mjs";
import { packedPlugin } from "./scripts/packed-plugin.mjs";
import { pageInputs, pageListPlugin } from "./scripts/pages.mjs";
import { pageFadePlugin } from "./scripts/page-fade-plugin.mjs";
import { themeInitPlugin } from "./scripts/theme-init-plugin.mjs";
import { drawnPagePlugin } from "./scripts/drawn-page-plugin.mjs";
import { siteChromePlugin } from "./scripts/site-chrome-plugin.mjs";
import { searchHeadPlugin } from "./scripts/search-head-plugin.mjs";
import { buildIdPlugin } from "./scripts/build-id-plugin.mjs";

// The dashboard, built into dist/dashboard: static files for the backend to serve from its
// own origin. A page is a folder of src/dashboard with an index.html and a page.json saying
// what it is (scripts/pages.mjs); the front one, at /app/, is the folder itself.
const root = resolve(import.meta.dirname, "src/dashboard");

export default defineConfig({
  root,
  base: "./",
  plugins: [
    guidePages(),
    cssCommentsPlugin(),
    preact(),
    joinFilesPlugin(),
    buildIdPlugin(import.meta.dirname),
    bootGuardPlugin(),
    firstScreenPlugin(),
    drawnPagePlugin(),
    siteChromePlugin(),
    appHeadPlugin(),
    staticPagesPlugin(),
    themeInitPlugin(),
    // After the color script: it names files on its tag.
    earlyStartPlugin(),
    fontsPlugin(),
    searchHeadPlugin(),
    pageListPlugin(),
    pageFadePlugin(),
    // Last: it packs the scripts as every plugin before it left them.
    packedPlugin(),
  ],
  build: {
    outDir: "../../dist/dashboard",
    emptyOutDir: true,
    target: "es2022",
    // Pages fetch a piece with import() (the first page does). The polyfill that would add
    // is only for browsers older than the ones this runs on, and it costs every page 389 B.
    modulePreload: { polyfill: false },
    rolldownOptions: {
      input: {
        ...pageInputs(root),
        // Not a page: the small script earlyStartPlugin puts at the top of every page.
        early: resolve(import.meta.dirname, "src/site/early-start.ts"),
      },
    },
  },
});
