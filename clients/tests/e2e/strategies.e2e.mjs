// The strategies page as a stranger from a search engine gets it: drawn into the built
// HTML, so it reads without scripts, and nothing moves when the script takes over.
// Run after `npm run build:dashboard`: `node tests/e2e/strategies.e2e.mjs`.
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const strategies = JSON.parse(
    readFileSync(join(root, "../backend/src/ontheclock/showcase/strategies.json"), "utf8"),
);
let failed = false;
const check = (ok, what) => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}`);
    failed ||= !ok;
};

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/strategies/index.html`;
const browser = await launchBrowser();
const phone = { viewport: { width: 390, height: 844 } };
try {
    const plain = await browser.newContext({ ...phone, javaScriptEnabled: false });
    let page = await plain.newPage();
    await page.goto(url);
    check(
        (await page.locator(".otg-row").count()) === strategies.strategies.length &&
            (await page.getByRole("heading", { level: 2 }).isVisible()),
        "with scripts off the answer and every strategy are there",
    );
    await page.locator(".otg-row > summary").first().click();
    check(
        await page.locator(".otg-row .otg-seasons").first().isVisible(),
        "and a row opens its seasons",
    );
    await plain.close();

    // The page as the server sends it while the stats page is not open to everyone: the
    // drawing is swapped for the boot guard's words, and none may stay once the app starts.
    {
        const undrawn =
            '<main id="app"><div class="otc-boot" data-boot>' +
            '<p class="otc-boot-first" role="status">Opening Handcuff…</p>' +
            '<div class="otc-boot-slow"><p>This is taking long. Your signal may be weak.</p>' +
            '<a href="" data-boot-reload>Reload</a></div></div></main>';
        const context = await browser.newContext(phone);
        await context.route(url, async (route) => {
            const response = await route.fetch();
            const drawing = /<!--drawn-->.*?<!--\/drawn-->/s;
            let html = await response.text();
            html = html.replace(drawing, undrawn).replace(drawing, "");
            await route.fulfill({ response, body: html });
        });
        const waiting = await context.newPage();
        await waiting.goto(url, { waitUntil: "networkidle" });
        await waiting.waitForTimeout(1500);
        check(
            !(await waiting.getByText("Opening Handcuff…").isVisible()) &&
                !(await waiting.getByText("This is taking long").isVisible()),
            "page not open to everyone: no waiting words stay after the app has started",
        );
        await context.close();
    }

    for (const [width, height] of [
        [390, 844],
        [1366, 800],
    ]) {
        const context = await browser.newContext({ viewport: { width, height } });
        await context.addInitScript(() => {
            globalThis.shifts = [];
            new globalThis.PerformanceObserver((list) => {
                for (const { startTime, value } of list.getEntries())
                    globalThis.shifts.push([startTime, value]);
            }).observe({ type: "layout-shift", buffered: true });
        });
        page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        // The page's scripts wait until the page as sent has been drawn whole. A busy machine
        // draws it half read (a row before its last words), which is not the script's doing.
        let letGo;
        const drawnWhole = new Promise((resolve) => (letGo = resolve));
        await page.route("**/assets/*.js", async (route) => {
            await drawnWhole;
            await route.continue();
        });
        await page.goto(url, { waitUntil: "commit" });
        await page.waitForFunction(() => globalThis.document.readyState !== "loading");
        const from = await page.evaluate(
            () =>
                new Promise((resolve) => {
                    const frame = globalThis.requestAnimationFrame;
                    frame(() => frame(() => resolve(globalThis.performance.now())));
                }),
        );
        letGo();
        await page.waitForLoadState("networkidle");
        await page.locator("svg.ots-chart").waitFor({ state: "attached" });
        const shifted = await page.evaluate(
            (start) =>
                globalThis.shifts
                    .filter(([when]) => when >= start)
                    .reduce((sum, [, value]) => sum + value, 0),
            from,
        );
        check(shifted === 0, `${width}px: nothing moves when the script takes over (${shifted})`);
        const answer = await page.locator("#otg-answer").boundingBox();
        check(answer.y < 300, `${width}px: the answer starts within the first 300 px`);
        check(errors.length === 0, `${width}px: no errors in the page (${errors.join("; ")})`);
        if (width < 500) {
            // A page still being read can paint the bar's icons before their labels.
            const moved = await page.evaluate(() => {
                const icons = () =>
                    [...globalThis.document.querySelectorAll(".ot-bar a svg")].map(
                        (icon) => icon.getBoundingClientRect().top,
                    );
                const before = icons();
                for (const link of globalThis.document.querySelectorAll(".ot-bar a"))
                    for (const node of [...link.childNodes]) if (node.nodeType === 3) node.remove();
                const after = icons();
                return before.length ? after.map((top, i) => Math.abs(top - before[i])) : [NaN];
            });
            check(
                moved.every((by) => by < 0.5),
                `the bar's icons sit the same without their labels (${moved.join(", ")})`,
            );
        }
        await context.close();
    }

    const context = await browser.newContext(phone);
    page = await context.newPage();
    await page.goto(`${url}#zero-rb`);
    const row = page.locator("details", { has: page.locator("#zero-rb") });
    await page.waitForFunction(
        () => globalThis.document.getElementById("zero-rb")?.closest("details")?.open,
    );
    // The row gets the focus a moment after it opens.
    await page.waitForFunction(() =>
        globalThis.document
            .getElementById("zero-rb")
            ?.closest("details")
            ?.contains(globalThis.document.activeElement),
    );
    const box = await row.boundingBox();
    check(box.y > -5 && box.y < 200, "a link to #zero-rb opens that row and brings it into view");
    await page.keyboard.press("Enter");
    check(!(await row.evaluate((d) => d.open)), "the row has the focus: Enter closes it");
    await context.close();

    // A slow style or picture keeps the page loading after its script has run, and the
    // browser's own jump to the link then takes the focus off the row. It must come back.
    const slow = await browser.newContext(phone);
    await slow.route(/\.(css|woff2|png|svg)$/, async (route) => {
        await new Promise((done) => setTimeout(done, 300));
        await route.continue();
    });
    page = await slow.newPage();
    await page.goto(`${url}#zero-rb`);
    const kept = await page
        .waitForFunction(() =>
            globalThis.document
                .getElementById("zero-rb")
                ?.closest("details")
                ?.contains(globalThis.document.activeElement),
        )
        .then(
            () => true,
            () => false,
        );
    check(kept, "a page still loading leaves the linked row with the focus");
    await slow.close();
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
