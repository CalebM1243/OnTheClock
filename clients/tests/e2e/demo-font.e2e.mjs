// The demo page draws the panel's headings in the site's headline font, from font files it
// loads itself (issue #1588). Every published picture of the panel is taken from this page
// (front page, Guide, store, link preview), so it must look like the real draft page.
//
//   npm run build:demo && node tests/e2e/demo-font.e2e.mjs
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../../dist/demo", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const TYPES = { ".js": "text/javascript", ".woff2": "font/woff2" };
const asked = [];
const server = createServer(async (request, response) => {
    const path = new URL(request.url, "http://x").pathname;
    try {
        const body = await readFile(join(root, path === "/" ? "index.html" : path));
        const type = Object.entries(TYPES).find(([end]) => path.endsWith(end))?.[1];
        response.setHeader("content-type", type ?? "text/html");
        response.end(body);
        asked.push(path);
    } catch {
        response.statusCode = 404;
        response.end();
    }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const browser = await launchBrowser();
const failed = [];

function check(ok, what) {
    console.log(`${ok ? "ok" : "not ok"}: ${what}`);
    if (!ok) failed.push(what);
}

try {
    const page = await browser.newPage({ viewport: { width: 1180, height: 696 } });
    // Nothing from outside: the font must be the page's own.
    await page.route(
        (url) => url.hostname !== "127.0.0.1",
        (route) => route.abort(),
    );
    await page.goto(
        `http://127.0.0.1:${server.address().port}/index.html?state=mine&tab=advice&frozen=1`,
    );
    await page.locator("#overlay [data-testid=otc-panel]").waitFor();
    await page.evaluate(() => document.fonts.ready);
    const seen = await page.evaluate(() => {
        const first = (selector) => {
            const part = document.querySelector(`#overlay ${selector}`);
            if (part === null) return null;
            return globalThis
                .getComputedStyle(part)
                .fontFamily.split(",")[0]
                .trim()
                .replaceAll('"', "");
        };
        return {
            clock: first(".otc-clock-head"),
            time: first(".otc-clock-time"),
            name: first(".otc-best-name"),
            loaded: [...document.fonts]
                .filter((face) => face.status === "loaded")
                .map((face) => `${face.family.replaceAll('"', "")} ${face.weight}`),
            drawn: document.fonts.check('700 24px "Barlow Condensed"'),
            body: globalThis.getComputedStyle(document.querySelector("#overlay .otc")).fontFamily,
        };
    });
    for (const part of ["clock", "time", "name"]) {
        check(
            seen[part] === "Barlow Condensed",
            `the ${part} heading's first font is the headline font (${seen[part]})`,
        );
    }
    check(
        seen.loaded.includes("Barlow Condensed 700") && seen.drawn,
        `the bold headline face is loaded (${seen.loaded.join(", ") || "none"})`,
    );
    check(
        asked.some((path) => /barlow-condensed-700-v1.*\.woff2$/.test(path)),
        "the font file came from the demo page's own folder",
    );
    check(!seen.body.includes("Barlow"), "the panel's body text keeps the body font");
    await page.close();
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
if (failed.length > 0) {
    console.error(`${failed.length} failed`);
    process.exit(1);
}
