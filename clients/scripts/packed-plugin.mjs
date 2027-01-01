// A Vite plugin for the dashboard build: beside each built script it leaves the same bytes
// packed with brotli at its tightest (`NAME.js.br`). The server sends that copy to a browser
// that takes brotli (backend/src/ontheclock/api/packed.py): about an eighth less to download
// on a first open than the gzip applied on the way out. Packing this tightly takes seconds
// for the whole build, so it is done here, once, and never while a browser waits.
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { brotliCompressSync, constants } from "node:zlib";

export const PACKED_SUFFIX = ".br";

/** Smaller files gain a few bytes at most. */
export const PACKED_FROM_BYTES = 1024;

/** `code` packed as tightly as brotli can. */
export function packed(code) {
    const bytes = Buffer.from(code);
    return brotliCompressSync(bytes, {
        params: {
            [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY,
            [constants.BROTLI_PARAM_MODE]: constants.BROTLI_MODE_TEXT,
            [constants.BROTLI_PARAM_SIZE_HINT]: bytes.length,
        },
    });
}

/** The scripts of `bundle` worth a packed copy: `[file name, packed bytes]` each. A copy that
 * came out no smaller than the script is left out. */
export function packedScripts(bundle) {
    const out = [];
    for (const one of Object.values(bundle)) {
        if (one.type !== "chunk" || !one.fileName.endsWith(".js")) continue;
        const size = Buffer.byteLength(one.code);
        if (size < PACKED_FROM_BYTES) continue;
        const bytes = packed(one.code);
        if (bytes.length < size) out.push([`${one.fileName}${PACKED_SUFFIX}`, bytes]);
    }
    return out;
}

export function packedPlugin() {
    return {
        name: "ontheclock-packed",
        apply: "build",
        // Once the files are written: what is packed is exactly what was put on disk.
        writeBundle(options, bundle) {
            for (const [name, bytes] of packedScripts(bundle))
                writeFileSync(join(options.dir, name), bytes);
        },
    };
}
