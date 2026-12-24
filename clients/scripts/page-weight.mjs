/**
 * How much code each dashboard page makes a phone download before it can show anything:
 * the gzip size of its HTML plus every script and style it loads (the same file counted
 * once), read from the built dist/dashboard. Pictures are left out: they are lazy.
 * `npm run check:weight` fails when a page goes over its budget in page-weight.json, so a
 * page's code cannot creep back up unnoticed. Budgets are about 25% above the sizes of
 * 12-23; raise one in the same change that adds code on purpose.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { resolve, dirname, join, relative, basename } from "node:path";
import { gzipSync } from "node:zlib";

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

/** Static imports of a built script (`import ... from "./x.js"`), the code it needs at once. */
export function staticImports(js) {
    const found = new Set();
    for (const m of js.matchAll(/(?:^|[;}\n])\s*import(?:[^"'();]*?from)?\s*["'](\.[^"']+)["']/g)) {
        found.add(m[1]);
    }
    return [...found];
}

/** Scripts a built script loads on demand (`import("./x.js")`), not at once. */
export function dynamicImports(js) {
    const found = new Set();
    for (const m of js.matchAll(/\bimport\(\s*["'`](\.[^"'`]+)["'`]\s*\)/g)) found.add(m[1]);
    return [...found];
}

/** The gzip size of `roots` and everything they load at once, each file counted once.
 * Also returns the scripts they fetch later (`import()`), for the caller to weigh on top. */
function weigh(roots, already = new Set()) {
    const seen = new Set(already);
    const queue = [...roots];
    const later = [];
    let bytes = 0;
    while (queue.length > 0) {
        const [current, isHtml] = queue.pop();
        if (seen.has(current)) continue;
        seen.add(current);
        const body = readFileSync(current);
        bytes += gzipSync(body).length;
        const text = body.toString("utf8");
        const refs = isHtml
            ? referencedFiles(text)
            : current.endsWith(".js")
              ? staticImports(text)
              : [];
        for (const ref of refs) queue.push([resolve(dirname(current), ref), false]);
        if (current.endsWith(".js")) {
            for (const ref of dynamicImports(text)) later.push(resolve(dirname(current), ref));
        }
    }
    return { bytes, seen, later };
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
        const first = weigh([[file, true]]);
        out[page] = first.bytes;
        // A page that fetches more code once it has started (the home page fetches the
        // front page or the draft page, whichever the visit needs) has one more weight for
        // each piece: what that visit downloads in all. Named by the piece's file name.
        for (const target of new Set(first.later)) {
            const name = basename(target).replace(/-[A-Za-z0-9_-]{8}\.js$/, "");
            out[`${page} +${name}`] = first.bytes + weigh([[target, false]], first.seen).bytes;
        }
    }
    return out;
}

if (import.meta.url === `file://${process.argv[1]}`) {
    const dist = resolve(import.meta.dirname, "../dist/dashboard");
    const budgets = JSON.parse(
        readFileSync(resolve(import.meta.dirname, "page-weight.json"), "utf8"),
    );
    const weights = pageWeights(dist);
    let bad = 0;
    for (const [page, bytes] of Object.entries(weights).sort()) {
        const limit = budgets[page];
        const note = limit === undefined ? "NO BUDGET" : bytes > limit ? "OVER" : "ok";
        if (note !== "ok") bad += 1;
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
    process.exit(bad === 0 ? 0 : 1);
}
