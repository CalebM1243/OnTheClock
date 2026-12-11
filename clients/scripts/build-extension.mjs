// Builds the browser extension into dist/extension: load that folder in Chrome with
// "Load unpacked" (chrome://extensions, developer mode).
//
// A content script and a service worker are each one classic script file, so each
// entry is bundled alone (Vite's library mode, one build per entry).
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import preact from "@preact/preset-vite";
import { build } from "vite";

const root = fileURLToPath(new URL("..", import.meta.url));
const source = `${root}src/extension`;
const out = `${root}dist/extension`;

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

for (const [name, entry, format] of [
    ["content", "content.ts", "iife"],
    ["background", "background.ts", "iife"],
    ["sleeper-tap", "sleeper-tap-main.ts", "iife"],
    ["espn-tap", "espn-tap-main.ts", "iife"],
    ["espn", "espn-content.ts", "iife"],
    ["options", "options.ts", "es"],
]) {
    await build({
        root,
        configFile: false,
        logLevel: "warn",
        plugins: [preact()],
        define: { "process.env.NODE_ENV": JSON.stringify("production") },
        build: {
            outDir: out,
            emptyOutDir: false,
            target: "chrome116",
            sourcemap: false,
            lib: {
                entry: `${source}/${entry}`,
                formats: [format],
                name: "ontheclock",
                fileName: () => `${name}.js`,
            },
        },
    });
}

cpSync(`${source}/manifest.json`, `${out}/manifest.json`);
const page = readFileSync(`${source}/options.html`, "utf8");
if (!page.includes('src="./options.ts"'))
    throw new Error("options.html no longer loads ./options.ts");
writeFileSync(`${out}/options.html`, page.replace('src="./options.ts"', 'src="./options.js"'));
console.log(`extension built in ${out}`);
