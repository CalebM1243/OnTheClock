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

    for (const [width, height] of [
        [390, 844],
        [1366, 800],
    ]) {
        const context = await browser.newContext({ viewport: { width, height } });
        await context.addInitScript(() => {
            globalThis.shifted = 0;
            new globalThis.PerformanceObserver((list) => {
                for (const entry of list.getEntries()) globalThis.shifted += entry.value;
            }).observe({ type: "layout-shift", buffered: true });
        });
        page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        await page.goto(url, { waitUntil: "networkidle" });
        await page.locator("svg.ots-chart").waitFor({ state: "attached" });
        const shifted = await page.evaluate(() => globalThis.shifted);
        check(shifted === 0, `${width}px: nothing moves when the script takes over (${shifted})`);
        const answer = await page.locator("#otg-answer").boundingBox();
        check(answer.y < 300, `${width}px: the answer starts within the first 300 px`);
        check(errors.length === 0, `${width}px: no errors in the page (${errors.join("; ")})`);
        await context.close();
    }

    const context = await browser.newContext(phone);
    page = await context.newPage();
    await page.goto(`${url}#zero-rb`);
    const row = page.locator("details", { has: page.locator("#zero-rb") });
    await page.waitForFunction(
        () => globalThis.document.getElementById("zero-rb")?.closest("details")?.open,
    );
    const box = await row.boundingBox();
    check(box.y > -5 && box.y < 200, "a link to #zero-rb opens that row and brings it into view");
    await page.keyboard.press("Enter");
    check(!(await row.evaluate((d) => d.open)), "the row has the focus: Enter closes it");
    await context.close();
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
