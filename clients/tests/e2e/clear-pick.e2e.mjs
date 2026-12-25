// The person's turn on a phone (390 x 664, Safari's bars showing): the card does not change
// height as the answer goes from unfinished to final, and the second choice's row is whole
// above the "My team" bar, with a toss-up and with the connection lost too. Run on the demo
// page, which feeds the real panel.
//
//   npm run build:demo && node tests/e2e/clear-pick.e2e.mjs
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

const server = createServer(async (request, response) => {
    const path = new URL(request.url, "http://x").pathname;
    try {
        const body = await readFile(join(root, path === "/" ? "index.html" : path));
        response.setHeader("content-type", path.endsWith(".js") ? "text/javascript" : "text/html");
        response.end(body);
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

async function measure(state) {
    const page = await browser.newPage({ viewport: { width: 390, height: 664 } });
    try {
        const base = `http://127.0.0.1:${server.address().port}`;
        await page.goto(`${base}/index.html?state=${state}&frozen=1`);
        await page.locator(".otc-card-lead").waitFor();
        return await page.evaluate(() => {
            const box = (selector) => document.querySelector(selector).getBoundingClientRect();
            return {
                card: Math.round(box(".otc-card-lead").height),
                second: box(".otc-table .otc-row").bottom,
                bar: box(".otc-foot").top,
            };
        });
    } finally {
        await page.close();
    }
}

try {
    const final = await measure("mine");
    const checking = await measure("checking");
    check(
        Math.abs(final.card - checking.card) <= 1,
        `the card is as tall unfinished (${checking.card}) as final (${final.card})`,
    );
    for (const state of ["mine", "checking", "tossup", "lost"]) {
        const { second, bar } = state === "mine" ? final : await measure(state);
        check(
            second <= bar,
            `${state}: the second choice ends at ${second}, above the bar at ${bar}`,
        );
    }
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
if (failed.length > 0) process.exit(1);
console.log("e2e: passed");
