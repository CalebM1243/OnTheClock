// Builds the browser extension into dist/extension: load that folder in Chrome with
// "Load unpacked" (chrome://extensions, developer mode).
//
// This is a development build: it reloads itself in Chrome after the next rebuild
// (src/extension/dev-reload.ts), so a rebuild is all an update takes. With --store
// (`npm run build:extension:store`) it is a build to publish: no build id, no
// dev-build.txt, no tabs permission, never reloads itself. --out <folder>
// builds into another folder than dist/extension.
//
// --hand is the store build for a zip installed by hand (`npm run package:extension`):
// no build id and no self-reload, but it carries the fingerprint of what goes into the
// extension (scripts/extension-fingerprint.mjs), so it can tell when the server has a
// newer one (src/extension/freshness.ts): nobody else updates a copy installed by hand.
//
// --webstore is the store build as the Chrome Web Store takes it
// (`npm run package:webstore`): no "key" (the store gives the item its own id and
// refuses a manifest with one), no host it could ask for but ESPN's data host (only for
// keeping leagues current with no tab open), and a settings page with no server address
// (see webstore.mjs and src/extension/store-page.ts).
//
// A content script and a service worker are each one classic script file, so each
// entry is bundled alone (Vite's library mode, one build per entry).
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import preact from "@preact/preset-vite";
import { build } from "vite";

import { pageRowsPlugin } from "./pages.mjs";

import { extensionFingerprint } from "./extension-fingerprint.mjs";
import { ICON_SIZES } from "./icons.mjs";
import { outFolder } from "./out-folder.mjs";
import { sourceFingerprint } from "./source-fingerprint.mjs";
import { forWebStore } from "./webstore.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
// The types are not committed. In a process of its own: it exits when they are current.
execFileSync(process.execPath, [`${root}scripts/gen-api.mjs`], { stdio: "inherit" });
const source = `${root}src/extension`;
const webstore = process.argv.includes("--webstore");
const hand = process.argv.includes("--hand");
const store = webstore || hand || process.argv.includes("--store");
// --out <folder>: build somewhere else than dist/extension (the folder a developer's
// Chrome loads unpacked), as packaging does, so a package never replaces that build.
// It must lie inside dist/: the folder is deleted first (see out-folder.mjs).
const out = outFolder(root, process.argv.slice(2));
// The source this build was made from (a store build is updated by the store: none).
const sourceId = store ? null : sourceFingerprint(root);
// The fingerprint of the extension's own code, only in a build installed by hand.
const extensionId = hand ? extensionFingerprint(root) : null;
const buildId = store ? null : `${Date.now().toString(36)}-${randomBytes(4).toString("hex")}`;

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

for (const [name, entry, format] of [
    ["content", "content.ts", "iife"],
    ["background", "background.ts", "iife"],
    ["sleeper-tap", "sleeper-tap-main.ts", "iife"],
    ["espn-tap", "espn-tap-main.ts", "iife"],
    ["espn", "espn-content.ts", "iife"],
    ["espn-league", "espn-league-content.ts", "iife"],
    ["options", "options.ts", "es"],
]) {
    await build({
        root,
        configFile: false,
        logLevel: "warn",
        plugins: [preact(), pageRowsPlugin()],
        define: {
            "process.env.NODE_ENV": JSON.stringify("production"),
            __OTC_DEV_BUILD__: JSON.stringify(buildId),
            __OTC_SOURCE__: JSON.stringify(sourceId),
            __OTC_EXT__: JSON.stringify(extensionId),
            __OTC_WEBSTORE__: JSON.stringify(webstore),
            // The players' picture addresses are built out; ESPN's room adds ESPN's own (#2810).
            __OTC_NO_PICTURES__: "true",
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

let manifest = JSON.parse(readFileSync(`${source}/manifest.json`, "utf8"));
if (webstore) manifest = forWebStore(manifest);
// tabs: to see an open draft page that has not reconnected yet (see
// src/extension/dev-reload.ts). `alarms` is in the manifest itself: every build uses it
// to keep opened ESPN leagues current (src/extension/espn-background.ts).
if (!store) manifest.permissions = [...manifest.permissions, "tabs"];
writeFileSync(`${out}/manifest.json`, `${JSON.stringify(manifest, null, 2)}\n`);
mkdirSync(`${out}/icons`, { recursive: true });
for (const size of ICON_SIZES)
    copyFileSync(`${source}/icons/icon-${size}.png`, `${out}/icons/icon-${size}.png`);
// The site's headline font for the panel (src/extension/card-font.ts), with its license.
mkdirSync(`${out}/fonts`, { recursive: true });
for (const file of ["OFL.txt", "barlow-condensed-600-v1.woff2", "barlow-condensed-700-v1.woff2"])
    copyFileSync(`${source}/../dashboard/public/fonts/${file}`, `${out}/fonts/${file}`);
// The settings page's Google button, in Google's font as their rules ask.
for (const file of ["OFL-google-sans.txt", "google-sans-500-signin-v1.woff2"])
    copyFileSync(`${source}/fonts/${file}`, `${out}/fonts/${file}`);
const page = readFileSync(`${source}/options.html`, "utf8");
if (!page.includes('src="./options.ts"'))
    throw new Error("options.html no longer loads ./options.ts");
writeFileSync(`${out}/options.html`, page.replace('src="./options.ts"', 'src="./options.js"'));
// Last of all, so a worker that looks mid-build never sees a new id before the
// files it names are all written.
if (buildId !== null) writeFileSync(`${out}/dev-build.txt`, `${buildId}\n`);
console.log(
    `extension built in ${out} (${webstore ? "Chrome Web Store build" : hand ? "hand-install build" : store ? "store build" : `development build ${buildId}`})`,
);
