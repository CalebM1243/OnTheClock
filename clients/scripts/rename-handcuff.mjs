// Step 1 of the rename: puts the product's new name, Handcuff, wherever a person reads
// the old one, OnTheClock. A script, not a one-off edit, so it can be run again on a
// newer main when other changes have added more text:
//
//     node clients/scripts/rename-handcuff.mjs          # from the repository root
//     node clients/scripts/rename-handcuff.mjs --check  # lists what is left, changes nothing
//
// What it leaves alone on purpose (steps 2 to 7 of the rename, after the January test):
// the repository's web address, `ONTHECLOCK_*` settings, package names, saved-data keys,
// cookies, and everything under the backend folders the January test loads. Names in
// code such as `onTheClock` (a draft turn, lower-case first letter) are never matched:
// only the capitalised brand "OnTheClock" is.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const check = process.argv.includes("--check");

/** Files outside clients/ whose text a person reads (sign-in pages, alerts, errors, listing). */
const BACKEND_TEXT = [
    "backend/src/ontheclock/api/auth.py",
    "backend/src/ontheclock/api/alerts.py",
    "backend/src/ontheclock/api/share.py",
    "backend/src/ontheclock/alerts_push/loop.py",
    "backend/src/ontheclock/main.py",
    "backend/tests/unit/test_alerts_espn.py",
    ".github/workflows/clients.yml",
    "backend/src/ontheclock/accounts.py",
    "backend/src/ontheclock/imports.py",
    "backend/src/ontheclock/problems/store.py",
    "README.md",
    "docs/STORE_LISTING.md",
];
const TEXT_EXT = /\.(ts|tsx|mjs|js|json|html|md|txt|webmanifest|css|yml)$/;
const SKIP =
    /(^|\/)(node_modules|package-lock\.json|rename-handcuff\.mjs|rename-handcuff\.test\.tsx)(\/|$)/;

// Protect what must keep the old name, swap, restore.
const KEEP = ["github.com/CalebM1243/OnTheClock", "ONTHECLOCK"];

export function rename(text) {
    const held = [];
    let out = text;
    KEEP.forEach((word, index) => {
        out = out.split(word).join(`\u0000${index}\u0000`);
        held.push(word);
    });
    out = out.replace(/\b(a|A)n OnTheClock/g, "$1 Handcuff").replace(/OnTheClock/g, "Handcuff");
    held.forEach((word, index) => {
        out = out.split(`\u0000${index}\u0000`).join(word);
    });
    return out;
}

const files = execFileSync("git", ["ls-files", "clients"], { cwd: root, encoding: "utf8" })
    .split("\n")
    .filter((file) => file && TEXT_EXT.test(file) && !SKIP.test(file))
    .concat(BACKEND_TEXT);

let changed = 0;
for (const file of files) {
    const path = join(root, file);
    const before = readFileSync(path, "utf8");
    const after = rename(before);
    if (after === before) continue;
    changed += 1;
    if (check) console.log(file);
    else writeFileSync(path, after);
}
console.log(check ? `${changed} files still say OnTheClock` : `${changed} files changed`);
