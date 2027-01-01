// The guillotine calculator as a stranger gets it: drawn into the built HTML so it reads
// without scripts, nothing moving when the script takes over, the answer changing as the
// numbers are typed, at 320, 390 and 1366 px, dark and light.
// Run after `npm run build:dashboard`: `node tests/e2e/guillotine.e2e.mjs`.
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { axeProblems, layoutProblems, targetProblems } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
let failed = false;
const check = (ok, what, found = "") => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}${ok ? "" : ` ${JSON.stringify(found)}`}`);
    failed ||= !ok;
};

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/guillotine/index.html`;
const browser = await launchBrowser();
try {
    const plain = await browser.newContext({
        viewport: { width: 390, height: 844 },
        javaScriptEnabled: false,
    });
    let page = await plain.newPage();
    await page.goto(url);
    check(
        (await page.getByText("88% to survive").isVisible()) &&
            (await page.locator(".otgl-table").count()) === 2,
        "with scripts off the answer and both tables are there",
    );
    await plain.close();

    for (const [width, height, scheme] of [
        [320, 640, "dark"],
        [390, 844, "dark"],
        [390, 844, "light"],
        [1366, 800, "dark"],
        [1366, 800, "light"],
    ]) {
        const touch = width < 700;
        const context = await browser.newContext({
            viewport: { width, height },
            colorScheme: scheme,
            bypassCSP: true, // the accessibility checker is put into the page
            hasTouch: touch,
            isMobile: touch,
            deviceScaleFactor: process.env.OTC_SHOTS ? 2 : 1,
        });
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
        // The page's script waits until the page as sent has been drawn whole. A slow machine
        // draws it half read (the logo before its word), which is not the script's doing.
        let letGo;
        const drawnWhole = new Promise((resolve) => (letGo = resolve));
        await page.route("**/assets/*.js", async (route) => {
            await drawnWhole;
            await route.continue();
        });
        await page.goto(url, { waitUntil: "commit" });
        await page.waitForFunction(() => document.readyState !== "loading");
        const from = await page.evaluate(
            () =>
                new Promise((resolve) => {
                    const frame = globalThis.requestAnimationFrame;
                    frame(() => frame(() => resolve(globalThis.performance.now())));
                }),
        );
        letGo();
        await page.waitForLoadState("networkidle");
        const at = `${width}px ${scheme}`;
        const shifted = await page.evaluate(
            (start) =>
                globalThis.shifts
                    .filter(([when]) => when >= start)
                    .reduce((sum, [, value]) => sum + value, 0),
            from,
        );
        check(shifted === 0, `${at}: nothing moves when the script takes over`, shifted);
        const answer = await page.locator(".otgl-big").boundingBox();
        check(width < 390 || answer.y < 330, `${at}: the answer is near the top`, answer);
        const narrow = await page.$$eval(".otgl-fields input", (all) =>
            all.filter((e) => e.offsetWidth < e.parentElement.offsetWidth - 1).map((e) => e.name),
        );
        check(narrow.length === 0, `${at}: every field fills its column`, narrow);
        const wide = await layoutProblems(page, "#app", width);
        check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
        const small = await targetProblems(page, ".ots-page", touch);
        check(small.length === 0, `${at}: taps are big enough`, small);
        const axe = await axeProblems(page, "#app");
        check(axe.length === 0, `${at}: the accessibility check passes`, axe);
        const amber = await page.locator('.ot-btn[data-kind="primary"]').count();
        check(amber <= 1, `${at}: never more than one amber button`, amber);
        if (process.env.OTC_SHOTS)
            await page.screenshot({
                path: `${process.env.OTC_SHOTS}/${width}-${scheme}.png`,
                fullPage: true,
            });
        await page.getByLabel("Your projection").fill("80");
        await page.getByText("52% to survive").waitFor();
        await page.getByLabel("Lowest other team").fill("120");
        await page.getByText(/can't all be true/).waitFor();
        await page.getByLabel("Lowest other team").fill("98");
        await page.getByLabel("Teams left").fill("2");
        await page.getByText(/to win$/).waitFor();
        check(errors.length === 0, `${at}: no errors in the page`, errors);
        if (process.env.OTC_SHOTS && width !== 320)
            await page.screenshot({ path: `${process.env.OTC_SHOTS}/${width}-${scheme}-two.png` });
        await context.close();
    }
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
