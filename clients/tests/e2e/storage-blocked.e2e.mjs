// A browser that blocks saved data (issue #1220): reading `window.localStorage` throws,
// and every page with scripts must still open.
//
//   npm run build:dashboard && node tests/e2e/storage-blocked.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after a minute and a half whatever happens.
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

/* global window, DOMException */
import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
/** "" is the front page a stranger gets; with a pasted league in the address it is the Draft page. */
const DRAFT = "?paste=1";
const PAGES = ["", DRAFT, "league/", "practice/", "board/", "account/", "stats/"];
/** The pages that say they will forget. */
const SAYS = [DRAFT, "league/", "practice/"];

setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000).unref();

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8" };

const server = createServer((request, response) => {
    const path = new URL(request.url ?? "/", "http://stand-in").pathname;
    let file = join(dashboard, normalize(path.slice("/app".length)));
    if (path.endsWith("/")) file = join(file, "index.html");
    if (path.startsWith("/app/") && file.startsWith(dashboard) && existsSync(file)) {
        response.writeHead(200, {
            "content-type": TYPES[extname(file)] ?? "application/octet-stream",
        });
        response.end(readFileSync(file));
        return;
    }
    response.writeHead(404, { "content-type": "application/json" });
    response.end('{"detail": "Not found"}');
});

check(existsSync(join(dashboard, "index.html")), "the dashboard is built");
await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);
try {
    const context = await browser.newContext({
        viewport: { width: 390, height: 844 },
        serviceWorkers: "block",
    });
    context.setDefaultTimeout(15_000);
    await context.addInitScript(() => {
        for (const name of ["localStorage", "sessionStorage"]) {
            Object.defineProperty(window, name, {
                get: () => {
                    throw new DOMException("blocked", "SecurityError");
                },
            });
        }
    });
    for (const name of PAGES) {
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        await page.goto(`${origin}/app/${name}`);
        await page.waitForFunction(
            () =>
                window.document.querySelector("h1") !== null &&
                !window.document.body.innerText.includes("Opening Handcuff"),
        );
        check(errors.length === 0, `/app/${name} opens ${errors.join(" | ")}`);
        const line = page.getByText("Your browser blocks saved data");
        // The heading can be drawn before the line: give a page that says it time to.
        if (SAYS.includes(name)) await line.first().waitFor();
        const lines = await line.count();
        check(lines === (SAYS.includes(name) ? 1 : 0), `/app/${name} says it where it matters`);
        await page.close();
    }
} finally {
    await browser.close();
    server.close();
}
