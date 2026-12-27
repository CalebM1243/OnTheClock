// The bottom bar's pages in a real browser: a little after a page is up, the other four are
// fetched into the browser's own store (site/early-start.ts), and a tap on the bar then draws
// the page without asking the server for it or for its code. A stranger's browser fetches
// nothing ahead. The server here sends what api/web.py sends: the five bar pages may be kept
// for five minutes, hashed files for good, everything else is asked for each time.
//
//   npm run build:dashboard && node tests/e2e/bar-ahead.e2e.mjs
import { existsSync, mkdtempSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { extname, join, posix } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, WAIT, check } from "./audit.mjs";
import { engineName, launchBrowser } from "./browser.mjs";

const dist = fileURLToPath(new URL("../../dist/dashboard", import.meta.url));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const BAR = ["/app/", "/app/league/", "/app/board/", "/app/stats/", "/app/account/"];
const TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript",
    ".json": "application/json",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".png": "image/png",
};

/** The built pages under /app/ with the server's own keeping rules; every request the
 * browser really made is noted in `asked`. The API answers "nothing here". */
function serveAsTheServerDoes(asked) {
    const server = createServer((request, response) => {
        const path = posix.normalize(decodeURIComponent(new URL(request.url, "http://x").pathname));
        asked.push(path);
        if (!path.startsWith("/app/")) {
            response.writeHead(path === "/auth/me" ? 401 : 200, {
                "content-type": "application/json",
                "cache-control": "no-store",
            });
            return response.end("{}");
        }
        const file = join(dist, path.slice(4), path.endsWith("/") ? "index.html" : "");
        if (!file.startsWith(dist) || !existsSync(file) || !statSync(file).isFile()) {
            response.writeHead(404, { "cache-control": "no-cache" });
            return response.end();
        }
        const kept = /^\/app\/(assets|fonts)\//.test(path)
            ? "public, max-age=31536000, immutable"
            : BAR.includes(path)
              ? "private, max-age=300, stale-while-revalidate=86400"
              : "no-cache";
        response.writeHead(200, {
            "content-type": TYPES[extname(file)] ?? "application/octet-stream",
            "cache-control": kept,
        });
        response.end(readFileSync(file));
    });
    return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

/** A phone with (`known`) or without a key on it. No request is rerouted here: a browser
 * whose requests are rerouted stops using its own store. */
/** A phone's browser as a person has it: what it fetched is kept on disk between pages.
 * Chromium keeps a store for a context made the usual way. WebKit keeps none for such a
 * context (it is a private window), so there the context is one with a folder of its own. */
async function phone(browser) {
    if (engineName() !== "webkit") return browser.newContext(PHONE);
    const { webkit } = await import("playwright-core");
    return webkit.launchPersistentContext(mkdtempSync(join(tmpdir(), "otc-bar-")), PHONE);
}

async function visitor(browser, known) {
    const context = await phone(browser);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    if (known)
        await page.addInitScript(() => {
            if (globalThis.localStorage.getItem("ontheclock.dashboard.v1") === null)
                globalThis.localStorage.setItem(
                    "ontheclock.dashboard.v1",
                    JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
                );
        });
    return { context, page };
}

const count = (asked, path) => asked.filter((one) => one === path).length;

/** What didn't hold, said together at the end: one run then tells the whole of what an
 * engine does differently, not only the first thing. */
const broken = [];
function claim(ok, what) {
    if (ok) console.log(`ok: ${what}`);
    else {
        console.log(`NOT SO: ${what}`);
        broken.push(what);
    }
}

async function someoneWithAKey(browser, base, asked) {
    const { context, page } = await visitor(browser, true);
    try {
        await page.goto(`${base}/app/stats/`);
        check(
            count(asked, "/app/next.json") === 0,
            "nothing is fetched ahead while the page loads",
        );
        const next = JSON.parse(readFileSync(join(dist, "next.json"), "utf8"));
        const code = [...new Set(Object.values(next).flat())];
        const last = `/app/${code[code.length - 1]}`;
        await page.waitForFunction(
            (file) => globalThis.performance.getEntriesByName(file).length > 0,
            new URL(last, base).href,
            { timeout: 30_000 },
        );
        for (const path of BAR.filter((one) => one !== "/app/stats/"))
            check(count(asked, path) === 1, `${path} was fetched ahead, once`);
        check(count(asked, "/app/stats/") === 1, "the page a person is on is not fetched again");
        const never = code.filter((file) => count(asked, `/app/${file}`) === 0);
        const twice = code.filter((file) => count(asked, `/app/${file}`) > 1);
        claim(never.length === 0, `all the code of the five pages was fetched (${never})`);
        claim(
            twice.length === 0,
            `no file of ${code.length} was fetched twice (${twice.length}: ${twice.slice(0, 6)})`,
        );

        for (const [label, path, names] of [
            ["Prep", "/app/board/", next.board],
            ["Account", "/app/account/", next.account],
            ["League", "/app/league/", next.league],
            ["Draft", "/app/", next.main],
        ]) {
            asked.length = 0;
            await page
                .locator("a:visible")
                .filter({ hasText: new RegExp(`^\\s*${label}\\s*$`) })
                .last()
                .click();
            await page.waitForURL(`${base}${path}`);
            await page.waitForLoadState("load");
            claim(
                count(asked, path) === 0,
                `a tap on ${label} draws the page without asking for it`,
            );
            const again = names.filter((file) => count(asked, `/app/${file}`) > 0);
            claim(
                again.length === 0,
                `a tap on ${label} asks for none of its code (${again.length}: ${again.slice(0, 6)})`,
            );
        }

        // A reload is a person asking for the newest: the browser asks the server.
        asked.length = 0;
        await page.reload();
        claim(count(asked, "/app/") === 1, "a reload asks the server for the page");
    } finally {
        await context.close();
    }
}

async function aStranger(browser, base, asked) {
    const { context, page } = await visitor(browser, false);
    try {
        asked.length = 0;
        await page.goto(`${base}/app/`);
        await page.waitForLoadState("load");
        await page.waitForTimeout(4000);
        check(count(asked, "/app/next.json") === 0, "a stranger's browser fetches nothing ahead");
        check(
            BAR.slice(1).every((path) => count(asked, path) === 0),
            "a stranger's browser asks for no other page",
        );
    } finally {
        await context.close();
    }
}

async function main() {
    const asked = [];
    const server = await serveAsTheServerDoes(asked);
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        await someoneWithAKey(browser, base, asked);
        await aStranger(browser, base, asked);
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    check(broken.length === 0, `everything held (${broken.length} did not)`);
    console.log("e2e: passed");
}

await main();
