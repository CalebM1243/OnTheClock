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
//
// With --webstore (`npm run package:webstore`) it is the zip to upload to the Chrome
// Web Store instead: the --webstore build (no "key", localhost only on request) in
// dist/package/webstore, the manifest at the zip's top as the store wants it, checked
// against the store's rules and ours (webstore.mjs) first, into
// dist/ontheclock-webstore-<version>.zip. docs/STORE_LISTING.md says how to upload it.
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { installSteps } from "./install-steps.mjs";
import { readPng } from "./png.mjs";
import { codeProblems, forWebStore, storeProblems } from "./webstore.mjs";
import { zip } from "./zip.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const webstore = process.argv.includes("--webstore");
// Its own folder: dist/extension is the development build a developer's Chrome loads
// unpacked, and a publishing build there would switch its self-reload off.
const built = join(root, "dist", "package", webstore ? "webstore" : "extension");

execFileSync(
    process.execPath,
    [
        join(root, "scripts", "build-extension.mjs"),
        webstore ? "--webstore" : "--store",
        "--out",
        built,
    ],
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

const names = walk(built).map((path) => relative(built, path).split(sep).join("/"));
// Both zips meet the store's rules: the hand-install one (for a friend, before the
// listing exists) differs only in keeping its "key" (a fixed id, which Google sign-in
// needs) and the localhost addresses at install, which forWebStore takes out to check.
{
    const iconSizes = Object.fromEntries(
        names
            .filter((name) => name.endsWith(".png"))
            .map((name) => [name, readPng(readFileSync(join(built, name))).width]),
    );
    const problems = [
        ...storeProblems(webstore ? manifest : forWebStore(manifest), names, iconSizes),
        ...names
            .filter((name) => /\.(js|html)$/.test(name))
            .flatMap((name) => codeProblems(name, readFileSync(join(built, name), "utf8"))),
    ];
    if (problems.length > 0)
        throw new Error(`the extension build isn't store-ready:\n  ${problems.join("\n  ")}`);
}

const folder = webstore ? "" : `OnTheClock-${manifest.version}/`;
const files = new Map();
for (const name of names) files.set(`${folder}${name}`, readFileSync(join(built, name)));
if (!webstore)
    files.set(
        "HOW-TO-INSTALL.txt",
        Buffer.from(installSteps(manifest.version, folder.slice(0, -1)), "utf8"),
    );

const out = join(
    root,
    "dist",
    `ontheclock-${webstore ? "webstore" : "extension"}-${manifest.version}.zip`,
);
writeFileSync(out, zip(files));
console.log(`packaged ${files.size} files in ${out}`);

/** Every file under `dir`. */
function walk(dir) {
    return readdirSync(dir)
        .map((name) => join(dir, name))
        .flatMap((path) => (statSync(path).isDirectory() ? walk(path) : [path]));
}
