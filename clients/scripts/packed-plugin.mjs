// A Vite plugin for the dashboard build: leaves NAME.js.br beside each script, packed as
// small as brotli packs. The server sends it to a browser that takes brotli
// (backend/src/ontheclock/api/packed.py); Railway's front door only packs gzip, about a
// seventh larger. Written last, from the files on disk, so it packs what is served.
import { readdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";
import { brotliCompress, constants } from "node:zlib";

const compress = promisify(brotliCompress);

/** `bytes` packed at the highest quality. */
export function packed(bytes) {
    return compress(bytes, {
        params: {
            [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY,
            [constants.BROTLI_PARAM_SIZE_HINT]: bytes.length,
        },
    });
}

/** Writes NAME.js.br beside every NAME.js in `folder`. */
export async function packScripts(folder) {
    const names = (await readdir(folder)).filter((name) => name.endsWith(".js"));
    await Promise.all(
        names.map(async (name) => {
            const file = join(folder, name);
            await writeFile(`${file}.br`, await packed(await readFile(file)));
        }),
    );
}

export function packedPlugin() {
    let out = "";
    return {
        name: "ontheclock-packed",
        apply: "build",
        configResolved(config) {
            out = join(config.root, config.build.outDir, config.build.assetsDir);
        },
        closeBundle: { order: "post", sequential: true, handler: () => packScripts(out) },
    };
}
