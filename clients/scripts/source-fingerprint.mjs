// A fingerprint of the client source: sha256 over every file under clients/src and
// clients/package-lock.json (sorted paths; the text files' line endings made LF, because
// Windows checks files out with CRLF). The extension build bakes it in and the dashboard
// build writes it to /app/build-id.json, so a copy of the extension that is older than
// the server's can tell (src/extension/freshness.ts).
import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { join, relative, sep } from "node:path";

/** Files whose line endings are normalised; anything else (icons, pictures) is hashed as is. */
const TEXT = /\.(?:ts|tsx|js|mjs|json|html|css|md|svg|webmanifest|txt)$/i;

function files(dir) {
    const out = [];
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
        const path = join(dir, entry.name);
        if (entry.isDirectory()) out.push(...files(path));
        else if (entry.isFile()) out.push(path);
    }
    return out;
}

/** The fingerprint of `root` (the clients/ folder): 64 hex characters. */
export function sourceFingerprint(root) {
    const hash = createHash("sha256");
    const paths = [...files(join(root, "src")), join(root, "package-lock.json")]
        .map((path) => relative(root, path).split(sep).join("/"))
        .sort();
    for (const path of paths) {
        let bytes = readFileSync(join(root, path));
        if (TEXT.test(path)) bytes = Buffer.from(bytes.toString("utf8").replace(/\r\n?/g, "\n"));
        hash.update(`${path}\0${bytes.length}\0`);
        hash.update(bytes);
    }
    return hash.digest("hex");
}
