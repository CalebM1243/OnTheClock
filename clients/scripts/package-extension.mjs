// Packages the extension for someone to install by hand ("Load unpacked"): builds the
// publishing build (no self-reload, fewest permissions; scripts/build-extension.mjs
// --store) into dist/package/extension, leaving the development build in
// dist/extension alone, and zips it, with the install steps, into
// dist/ontheclock-extension-<version>.zip.
//
// The zip holds one folder, OnTheClock-<version>/ (the folder to load), and
// HOW-TO-INSTALL.txt. The same sources always make the same zip (see zip.mjs).
//
//     npm run package:extension
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { installSteps } from "./install-steps.mjs";
import { zip } from "./zip.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
// Its own folder: dist/extension is the development build a developer's Chrome loads
// unpacked, and a publishing build there would switch its self-reload off.
const built = join(root, "dist", "package", "extension");

execFileSync(
    process.execPath,
    [join(root, "scripts", "build-extension.mjs"), "--store", "--out", built],
    { stdio: "inherit", timeout: 180_000 },
);

const manifest = JSON.parse(readFileSync(join(built, "manifest.json"), "utf8"));
const pkg = JSON.parse(readFileSync(join(root, "package.json"), "utf8"));
if (manifest.version !== pkg.version) {
    throw new Error(
        `manifest.json says ${manifest.version} but package.json says ${pkg.version}: make them the same`,
    );
}
// A development build would reload itself and ask for more permissions.
for (const devOnly of ["dev-build.txt"]) {
    if (readdirSync(built).includes(devOnly))
        throw new Error(`${devOnly} is in a publishing build`);
}

const folder = `OnTheClock-${manifest.version}`;
const files = new Map();
for (const path of walk(built)) {
    files.set(`${folder}/${relative(built, path).split(sep).join("/")}`, readFileSync(path));
}
files.set("HOW-TO-INSTALL.txt", Buffer.from(installSteps(manifest.version, folder), "utf8"));

const out = join(root, "dist", `ontheclock-extension-${manifest.version}.zip`);
writeFileSync(out, zip(files));
console.log(`packaged ${files.size} files in ${out}`);

/** Every file under `dir`. */
function walk(dir) {
    return readdirSync(dir)
        .map((name) => join(dir, name))
        .flatMap((path) => (statSync(path).isDirectory() ? walk(path) : [path]));
}
