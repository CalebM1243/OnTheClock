/**
 * How much code each dashboard page makes a phone download before it can show anything:
 * the gzip size of its HTML plus every script and style it loads (the same file counted
 * once), read from a build made for it. Pictures are left out: they are lazy.
 * `npm run check:weight` fails when a page goes over its budget in page-weight.json, so a
 * page's code cannot creep back up unnoticed. On 12-29 every budget more
 * than 5% above its page's size was brought down to that; raise one in the same change that
 * adds code on purpose.
 *
 * A raise goes in a file of its own, page-weight-raises/<branch>.json, such as
 * {"league": 620}: the limit is page-weight.json's number plus every raise. Two changes
 * then never edit the same line, so one merging doesn't make the other conflict.
 * A raise is the size needed, with its reason in the pull request, not spare room.
 * `npm run weight:raise` writes the file with what this change adds over main.
 * A page over its limit by no more than DRIFT (3%) passes when this change did not add more
 * than FREE to it: changes that each fitted can add up past the limit, and that must not
 * turn main red (12-28). Only then is the commit the change is on built too, to see what
 * the change added. A raise covers what its change added, not what others had already
 * drifted, so the 3% is counted from what was raised on purpose and can't be had again.
 * `node scripts/page-weight.mjs --fold` moves the raises into page-weight.json (the limits
 * stay the same); do that in a change of its own, when little else is open.
 */
import { execFileSync } from "node:child_process";
import {
    existsSync,
    mkdirSync,
    mkdtempSync,
    readFileSync,
    readdirSync,
    rmSync,
    statSync,
    symlinkSync,
    unlinkSync,
    writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname, join, relative, basename } from "node:path";
import { pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";

const BUDGETS = "page-weight.json";
const RAISES = "page-weight-raises";
/** What one change may add to a page that others have already filled past its limit. */
export const FREE = 1000;
/** How far past its limit small changes may take a page together. */
export const drift = (limit) => Math.round(limit * 0.03);

/** The raise files' names, in order; none when the folder is not there. */
function raiseFiles(folder) {
    const raises = join(folder, RAISES);
    if (!existsSync(raises)) return [];
    return readdirSync(raises)
        .filter((name) => name.endsWith(".json"))
        .sort();
}

/** Every page's limit: its number in `folder`'s page-weight.json plus every raise, leaving
 * out the raise file named `without`. */
export function limits(folder, without = null) {
    const out = JSON.parse(readFileSync(join(folder, BUDGETS), "utf8"));
    for (const name of raiseFiles(folder)) {
        if (name === without) continue;
        const raise = JSON.parse(readFileSync(join(folder, RAISES, name), "utf8"));
        for (const [page, bytes] of Object.entries(raise)) {
            // Above nothing: a raise file can't lower another change's limit.
            if (!Number.isInteger(bytes) || bytes <= 0)
                throw new Error(`${RAISES}/${name}: "${page}" is not a whole number above 0`);
            out[page] = (out[page] ?? 0) + bytes;
        }
    }
    return out;
}

/** The raise a change needs: for each page over its limit, all the change added to it (`now`
 * less `before`), up to the next 10 bytes. The whole growth, not only what is over, so that
 * two changes merged one after the other are still within the limit. Not what others had
 * already drifted over it, which stays counted against DRIFT, except the part past DRIFT. */
export function raiseFor(now, before, limit) {
    const out = {};
    for (const [page, bytes] of Object.entries(now).sort()) {
        const over = bytes - (limit[page] ?? 0);
        if (over <= 0) continue;
        const added = bytes - (before[page] ?? 0);
        const raise = Math.max(added, over - drift(limit[page] ?? 0));
        if (raise > 0) out[page] = Math.ceil(raise / 10) * 10;
    }
    return out;
}

/** What the check says of one page: "ok", "drift" (over its limit by what smaller changes
 * added up to, let through) or "OVER" / "NO BUDGET", which fail. `before` is the page's size
 * without this change and `raised` what the change's own raise gives it; `onMain`: main's own
 * run, where every change has had its check. */
export function judge(bytes, limit, before, onMain, raised = 0) {
    if (limit === undefined) return "NO BUDGET";
    if (bytes <= limit) return "ok";
    if (bytes > limit + drift(limit)) return "OVER";
    if (onMain) return "drift";
    return before !== undefined && bytes - before - raised <= FREE ? "drift" : "OVER";
}

/** Write every raise into page-weight.json and delete the raise files. */
export function fold(folder) {
    const sum = limits(folder);
    writeFileSync(join(folder, BUDGETS), `${JSON.stringify(sum, null, 2)}\n`);
    for (const name of raiseFiles(folder)) rmSync(join(folder, RAISES, name));
}

/** Files a page's HTML pulls in before first paint: scripts, preloads and style sheets. */
export function referencedFiles(html) {
    const found = new Set();
    const tag = /<(script|link)\b[^>]*>/gi;
    for (const match of html.matchAll(tag)) {
        const text = match[0];
        const isLink = match[1].toLowerCase() === "link";
        if (isLink && !/rel="(stylesheet|modulepreload)"/.test(text)) continue;
        const ref = /(?:src|href)="([^"]+)"/.exec(text);
        if (ref !== null && !/^(https?:|data:|\/\/)/.test(ref[1])) found.add(ref[1]);
    }
    return [...found];
}

/** Scripts a built script loads later, with `import("./x.js")`. */
export function laterImports(js) {
    return [...js.matchAll(/\bimport\(\s*["'`](\.[^"'`]+\.js)["'`]/g)].map((m) => m[1]);
}

/** Static imports of a built script (`import ... from "./x.js"`), the code it needs at once. */
export function staticImports(js) {
    const found = new Set();
    for (const m of js.matchAll(/(?:^|[;}\n])\s*import(?:[^"'();]*?from)?\s*["'](\.[^"']+)["']/g)) {
        found.add(m[1]);
    }
    return [...found];
}

export function pageWeights(dist) {
    const pages = {};
    const walk = (dir) => {
        for (const name of readdirSync(dir)) {
            const full = join(dir, name);
            if (statSync(full).isDirectory()) walk(full);
            else if (name === "index.html") pages[relative(dist, dirname(full)) || "."] = full;
        }
    };
    walk(dist);
    const out = {};
    for (const [page, file] of Object.entries(pages)) {
        const seen = new Set();
        const later = [];
        out[page] = weigh([file], seen, later);
        if (page === ".") {
            // The home page fetches the front page or the draft page, whichever the visit
            // needs: one weight for each piece (what that visit downloads in all), not their sum.
            for (const target of new Set(later)) {
                const name = basename(target).replace(/-[A-Za-z0-9_-]{8}\.js$/, "");
                out[`${page} +${name}`] = out[page] + weigh([target], new Set(seen), []);
            }
        } else if (later.length > 0) {
            // What the page fetches only when asked has a budget of its own: all of it,
            // what those parts fetch in turn too (each page under More).
            out[`${page}+later`] = weigh(later, seen, null);
        }
    }
    return out;
}

/** The gzip size of these files and all they need at once, skipping what `seen` holds. What
 * they load later is listed in `later`; with `null` there, it is weighed with them. */
function weigh(files, seen, later) {
    const queue = [...files];
    let bytes = 0;
    while (queue.length > 0) {
        const current = queue.pop();
        if (seen.has(current)) continue;
        seen.add(current);
        const body = readFileSync(current);
        bytes += gzipSync(body).length;
        const text = body.toString("utf8");
        const js = current.endsWith(".js");
        const refs = current.endsWith(".html")
            ? referencedFiles(text)
            : js
              ? staticImports(text)
              : [];
        for (const ref of refs) queue.push(resolve(dirname(current), ref));
        if (js) {
            const into = later ?? queue;
            for (const ref of laterImports(text)) into.push(resolve(dirname(current), ref));
        }
    }
    return bytes;
}

/** The fonts' bytes beside every page's weight, all of a built dist/dashboard. */
function measure(dist) {
    const fonts = readdirSync(resolve(dist, "fonts"))
        .filter((name) => name.endsWith(".woff2"))
        .reduce((sum, name) => sum + statSync(resolve(dist, "fonts", name)).size, 0);
    return { ...pageWeights(dist), fonts };
}

const clients = resolve(import.meta.dirname, "..");
const git = (...args) => execFileSync("git", args, { cwd: clients, encoding: "utf8" }).trim();

/** What every page weighs in `folder`'s code, from a build of its own that leaves the pages'
 * shared files unjoined (scripts/join-files-plugin.mjs). Which files are joined changes with
 * every page's code, so a page's size would move by kilobytes for a change to another page. */
function measureCode(folder) {
    const out = mkdtempSync(join(tmpdir(), "weight-build-"));
    try {
        execFileSync("npm", ["run", "build:dashboard", "--", "--outDir", out, "--emptyOutDir"], {
            cwd: folder,
            env: { ...process.env, ONTHECLOCK_JOIN_FILES: "off" },
            stdio: "ignore",
            shell: process.platform === "win32",
        });
        return measure(out);
    } finally {
        rmSync(out, { recursive: true, force: true });
    }
}

/** The weights of the dashboard as built from `commit`, in a checkout of its own, and the
 * limits it had. */
function measureCommit(commit) {
    const work = mkdtempSync(join(tmpdir(), "weight-base-"));
    const borrowed = join(work, "clients/node_modules");
    try {
        git("worktree", "add", "--detach", work, commit);
        symlinkSync(resolve(clients, "node_modules"), borrowed, "junction");
        return {
            weights: measureCode(join(work, "clients")),
            budgets: limits(join(work, "clients/scripts")),
        };
    } finally {
        // The link goes first: on Windows, removing the worktree can follow it and
        // delete what it points to, this checkout's own node_modules.
        if (existsSync(borrowed)) unlinkSync(borrowed);
        git("worktree", "remove", "--force", work);
    }
}

/** The commit this change is on: in a pull request's run, the first parent of the merge CI
 * checks out; elsewhere, where the branch left main. */
function baseCommit() {
    if (process.env.GITHUB_EVENT_NAME === "pull_request") return git("rev-parse", "HEAD^1");
    return git("merge-base", "HEAD", "origin/main");
}

/** Build this checkout and the commit it branched from main at, and write this branch's
 * raise file. */
function writeRaise() {
    const branch = git("rev-parse", "--abbrev-ref", "HEAD").replace(/[^A-Za-z0-9]+/g, "-");
    const base = git("merge-base", "HEAD", "origin/main");
    // A file of this name that main already has belongs to an earlier change: leave it.
    let name = `${branch}.json`;
    for (let n = 2; git("ls-tree", base, `scripts/${RAISES}/${name}`) !== ""; n += 1)
        name = `${branch}-${n}.json`;
    const now = measureCode(clients);
    const before = measureCommit(base).weights;
    const raise = raiseFor(now, before, limits(import.meta.dirname, name));
    const file = resolve(import.meta.dirname, RAISES, name);
    if (Object.keys(raise).length === 0) {
        rmSync(file, { force: true });
        console.log("Every page is within its limit: no raise needed.");
        return;
    }
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, `${JSON.stringify(raise, null, 2)}\n`);
    console.log(`Wrote ${relative(clients, file)}: ${JSON.stringify(raise)}`);
}

function check() {
    const budgets = limits(import.meta.dirname);
    const weights = measureCode(clients);
    let bad = 0;
    // The fonts are cached for a year and shared by every page: one budget of their own.
    const fontLimit = budgets.fonts;
    delete budgets.fonts;
    const fontBytes = weights.fonts;
    delete weights.fonts;
    const fontsOver = fontLimit === undefined || fontBytes > fontLimit;
    if (fontsOver) bad += 1;
    console.log(
        `${fontsOver ? "OVER" : "ok"}        fonts        ${String(fontBytes).padStart(7)} B      (budget ${fontLimit ?? "-"})`,
    );
    const onMain = process.env.GITHUB_EVENT_NAME === "push";
    // The base is built only when a page is over its limit, to see what this change added.
    const needed = Object.entries(weights).some(
        ([page, bytes]) =>
            judge(bytes, budgets[page], bytes, onMain) !==
            judge(bytes, budgets[page], undefined, onMain),
    );
    let base = { weights: {}, budgets: {} };
    if (needed) {
        try {
            base = measureCommit(baseCommit());
        } catch (error) {
            console.log(`Couldn't build the base to compare with: ${error.message.split("\n")[0]}`);
        }
    }
    for (const [page, bytes] of Object.entries(weights).sort()) {
        const limit = budgets[page];
        const raised = limit - (base.budgets[page] ?? limit);
        const note = judge(bytes, limit, base.weights[page], onMain, raised);
        if (note === "OVER" || note === "NO BUDGET") bad += 1;
        console.log(
            `${note.padEnd(9)} ${page.padEnd(12)} ${String(bytes).padStart(7)} B gzip  (budget ${limit ?? "-"})`,
        );
    }
    for (const page of Object.keys(budgets)) {
        if (!(page in weights)) {
            console.log(`MISSING   ${page}`);
            bad += 1;
        }
    }
    if (bad > 0)
        console.log(
            "Added on purpose? `npm run weight:raise` writes the raise (don't edit the json).",
        );
    // Not process.exit(): on Node 24 it can wait forever for V8's background compilers, and
    // CI killed checks that had passed (#2480). package.json also turns those compilers off.
    process.exitCode = bad === 0 ? 0 : 1;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
    if (process.argv.includes("--raise")) writeRaise();
    else if (process.argv.includes("--fold")) fold(import.meta.dirname);
    else check();
}
