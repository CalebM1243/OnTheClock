// The playoff-odds chart read by touch on a phone: a finger dragged across it marks a week,
// with a line, a card and words for a screen reader; the League page's own sideways drag
// leaves the chart alone; lifting the finger puts the chart back; the arrow keys do the same.
//
//   npm run build:dashboard && node tests/e2e/odds-scrub.e2e.mjs
//   OTC_ENGINE=webkit node tests/e2e/odds-scrub.e2e.mjs   (keys only: its touches need Chromium)
//
// Made-up league; nothing reaches the internet. The whole run is stopped after a minute.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { engineName, launchBrowser } from "./browser.mjs";
import { PHONES, phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000).unref();

const title = (page) => page.locator("h1").first().textContent();
const card = (page) => page.locator(".otl-scrub-card");
const said = (page) => page.locator('.otl-scrub [role="status"]').textContent();

const site = await serve(join(root, "dist/dashboard"));
const browser = await launchBrowser();
try {
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.goto(`http://127.0.0.1:${site.address().port}/league/`);
    await settled(page);
    await page.waitForTimeout(2000);
    await page
        .getByRole("group", { name: "Section" })
        .getByRole("button", { name: "More", exact: true })
        .tap();
    await page.getByRole("button", { name: /^Playoff odds/ }).tap();
    const box = page.locator(".otl-scrub");
    await box.waitFor();
    await box.evaluate((e) => e.scrollIntoView({ block: "center" }));
    await page.waitForTimeout(600);
    check((await card(page).count()) === 0, "nothing is marked before the chart is touched");

    await box.focus();
    await page.keyboard.press("ArrowLeft");
    const newest = await said(page);
    check(
        /^After week \d+: /.test(newest),
        `an arrow key marks the newest week and says it (${newest})`,
    );
    await page.keyboard.press("Home");
    check((await said(page)).startsWith("After week 1:"), "Home goes to the first week");
    check(
        (await page.locator(".otl-scrub-marks circle").count()) > 1,
        "every team's line has a dot there",
    );
    await page.keyboard.press("Escape");
    check((await card(page).count()) === 0, "Escape puts the chart back");

    if (engineName() === "chromium") {
        const at = await box.boundingBox();
        const cdp = await context.newCDPSession(page);
        const touch = (type, x, y) =>
            cdp.send("Input.dispatchTouchEvent", {
                type,
                touchPoints: type === "touchEnd" ? [] : [{ x, y, id: 1 }],
            });
        const y = at.y + at.height / 2;
        await touch("touchStart", at.x + at.width * 0.85, y);
        for (let part = 0.85; part >= 0.15; part -= 0.05) {
            await touch("touchMove", at.x + at.width * part, y);
            await page.waitForTimeout(16);
        }
        check((await card(page).count()) === 1, "a finger dragged across the chart shows the card");
        await touch("touchMove", at.x + 2, y);
        await page.waitForTimeout(100);
        const first = await said(page);
        check(
            first.startsWith("After week 1:"),
            `at the left end it reads the first week (${first})`,
        );
        const inside = await card(page).evaluate((e) => {
            const own = e.getBoundingClientRect();
            return own.left >= 0 && own.right <= globalThis.innerWidth;
        });
        check(inside, "the card stays on the screen");
        await touch("touchEnd", 0, 0);
        await page.waitForTimeout(500);
        check((await card(page).count()) === 0, "lifting the finger puts the chart back");
        check((await title(page)) === "Playoff odds", "and the drag did not change the League tab");
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    site.close();
}
