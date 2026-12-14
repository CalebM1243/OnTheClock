// Builds the browser extension into dist/extension: load that folder in Chrome with
// "Load unpacked" (chrome://extensions, developer mode).
//
// This is a development build: it reloads itself in Chrome after the next rebuild
// (src/extension/dev-reload.ts), so a rebuild is all an update takes. With --store
// (`npm run build:extension:store`) it is a build to publish: no build id, no
// dev-build.txt, no alarms or tabs permission, never reloads itself. --out <folder>
// builds into another folder than dist/extension.
//
// A content script and a service worker are each one classic script file, so each
// entry is bundled alone (Vite's library mode, one build per entry).
import { randomBytes } from "node:crypto";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import preact from "@preact/preset-vite";
import { build } from "vite";

const root = fileURLToPath(new URL("..", import.meta.url));
const source = `${root}src/extension`;
const store = process.argv.includes("--store");
// --out <folder>: build somewhere else than dist/extension (the folder a developer's
// Chrome loads unpacked), as packaging does, so a package never replaces that build.
const outAt = process.argv.indexOf("--out");
const out = outAt === -1 ? `${root}dist/extension` : resolve(root, process.argv[outAt + 1] ?? "");
if (outAt !== -1 && (process.argv[outAt + 1] ?? "") === "") throw new Error("--out needs a folder");
const buildId = store ? null : `${Date.now().toString(36)}-${randomBytes(4).toString("hex")}`;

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
        define: {
            "process.env.NODE_ENV": JSON.stringify("production"),
            __OTC_DEV_BUILD__: JSON.stringify(buildId),
        },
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

const manifest = JSON.parse(readFileSync(`${source}/manifest.json`, "utf8"));
// alarms: to wake the worker to look for a rebuild; tabs: to see an open draft page
// that has not reconnected yet (see src/extension/dev-reload.ts).
if (!store) manifest.permissions = [...manifest.permissions, "alarms", "tabs"];
writeFileSync(`${out}/manifest.json`, `${JSON.stringify(manifest, null, 2)}\n`);
const page = readFileSync(`${source}/options.html`, "utf8");
if (!page.includes('src="./options.ts"'))
    throw new Error("options.html no longer loads ./options.ts");
writeFileSync(`${out}/options.html`, page.replace('src="./options.ts"', 'src="./options.js"'));
// Last of all, so a worker that looks mid-build never sees a new id before the
// files it names are all written.
if (buildId !== null) writeFileSync(`${out}/dev-build.txt`, `${buildId}\n`);
console.log(
    `extension built in ${out} (${store ? "store build" : `development build ${buildId}`})`,
);
