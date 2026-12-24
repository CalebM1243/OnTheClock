// Puts the zip `npm run package:extension` made, and a small info file, in the built
// dashboard, so the server hands it out at /app/extension/ (docker image: backend/Dockerfile):
//
//     npm run build:dashboard && npm run package:extension && node scripts/publish-extension.mjs
//
// It is the hand-install zip, never the web store one (that has no "key", so Google sign-in
// refuses it). Fails when the zip is missing or empty, so an image can't ship without it.
import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { extensionFingerprint } from "./extension-fingerprint.mjs";

/**
 * @param {string} root the clients/ folder (its src and package-lock.json are fingerprinted)
 * @param {string} dist the dist folder holding the zip and the built dashboard
 * @returns {{version: string, source: string, size: number, sha256: string}} what extension.json says
 */
export function publishExtension(root, dist) {
    const version = JSON.parse(readFileSync(join(root, "package.json"), "utf8")).version;
    const zip = join(dist, `ontheclock-extension-${version}.zip`);
    const into = join(dist, "dashboard", "extension");
    const size = statSync(zip, { throwIfNoEntry: false })?.size ?? 0;
    if (size === 0)
        throw new Error(`${zip} is missing or empty: run npm run package:extension first`);
    if (statSync(join(into, "index.html"), { throwIfNoEntry: false })?.isFile() !== true) {
        throw new Error(`${into}/index.html is missing: run npm run build:dashboard first`);
    }
    mkdirSync(into, { recursive: true });
    copyFileSync(zip, join(into, "ontheclock-extension.zip"));
    const bytes = readFileSync(zip);
    const info = {
        version,
        source: extensionFingerprint(root),
        size: bytes.length,
        sha256: createHash("sha256").update(bytes).digest("hex"),
    };
    writeFileSync(join(into, "extension.json"), `${JSON.stringify(info, null, 2)}\n`);
    return info;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const root = fileURLToPath(new URL("..", import.meta.url));
    const info = publishExtension(root, join(root, "dist"));
    console.log(`published the extension zip (${info.size} bytes, version ${info.version})`);
}
