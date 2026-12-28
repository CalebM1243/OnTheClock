// A fingerprint of what goes into the browser extension, and nothing else: every source
// file the extension's entry points import (followed through `import`/`export ... from`
// and `import("...")`), its manifest, settings page and icons, and package-lock.json.
// A change to a dashboard page that the extension does not import leaves it as it was, so
// a copy installed by hand is asked to update only when its own code changed
// (src/extension/freshness.ts). Line endings of text files are made LF first, because
// Windows checks files out with CRLF (as source-fingerprint.mjs does).
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";

/** The entry points scripts/build-extension.mjs bundles. */
export const ENTRIES = [
    "content.ts",
    "background.ts",
    "sleeper-tap-main.ts",
    "espn-tap-main.ts",
    "espn-content.ts",
    "espn-league-content.ts",
    "options.ts",
];

const SPECIFIER = /(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)["'](\.{1,2}\/[^"']+)["']/g;
const EXTENSIONS = ["", ".ts", ".tsx", ".js", ".mjs", "/index.ts", "/index.tsx"];
const TEXT = /\.(?:ts|tsx|js|mjs|json|html|css|md|svg|txt)$/i;

function resolveImport(from, specifier) {
    const base = resolve(dirname(from), specifier);
    for (const extension of EXTENSIONS) {
        const candidate = `${base}${extension}`;
        if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
    }
    throw new Error(`${from} imports ${specifier}, which is not a file`);
}

/** Every source file the extension's entry points need, as paths under `root`. */
export function extensionSources(root) {
    const seen = new Set();
    const queue = ENTRIES.map((entry) => join(root, "src", "extension", entry));
    while (queue.length > 0) {
        const file = queue.pop();
        if (seen.has(file)) continue;
        seen.add(file);
        if (!/\.(?:ts|tsx|js|mjs)$/.test(file)) continue;
        for (const match of readFileSync(file, "utf8").matchAll(SPECIFIER)) {
            queue.push(resolveImport(file, match[1]));
        }
    }
    return [...seen];
}

function walk(dir) {
    return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
        const path = join(dir, entry.name);
        return entry.isDirectory() ? walk(path) : [path];
    });
}

/** The fingerprint of `root` (the clients/ folder): 64 hex characters. */
export function extensionFingerprint(root) {
    const extra = [
        ...walk(join(root, "src", "extension")).filter((f) => /\.(?:json|html|png)$/.test(f)),
        // Each page's facts, which the extension's report names are written from
        // (src/site/page-files.ts reads them by pattern, so no import names them).
        ...walk(join(root, "src", "dashboard")).filter((f) => f.endsWith("page.json")),
        join(root, "package-lock.json"),
    ];
    const paths = [...new Set([...extensionSources(root), ...extra])]
        .map((path) => relative(root, path).split(sep).join("/"))
        .sort();
    const hash = createHash("sha256");
    for (const path of paths) {
        let bytes = readFileSync(join(root, path));
        if (TEXT.test(path)) bytes = Buffer.from(bytes.toString("utf8").replace(/\r\n?/g, "\n"));
        hash.update(`${path}\0${bytes.length}\0`);
        hash.update(bytes);
    }
    return hash.digest("hex");
}
