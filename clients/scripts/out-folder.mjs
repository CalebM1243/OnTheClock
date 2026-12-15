// Where scripts/build-extension.mjs writes (and first deletes): dist/extension, or the
// folder given with --out, which must lie strictly inside dist/ so a slip such as
// `--out .` or `--out ..` can never delete clients/ or the repository.
import { isAbsolute, relative, resolve, sep } from "node:path";

/**
 * @param {string} root the clients/ folder
 * @param {readonly string[]} argv the command's arguments
 * @returns {string} the absolute folder to build into
 */
export function outFolder(root, argv) {
    const dist = resolve(root, "dist");
    const at = argv.indexOf("--out");
    if (at === -1) return resolve(dist, "extension");
    const given = argv[at + 1] ?? "";
    if (given === "" || given.startsWith("--")) throw new Error("--out needs a folder");
    const out = resolve(root, given);
    const inside = relative(dist, out);
    if (inside === "" || inside === ".." || inside.startsWith(`..${sep}`) || isAbsolute(inside)) {
        throw new Error(`--out must be a folder inside ${dist}, not ${out}`);
    }
    return out;
}
