// Picking a trade on "Teams" (#3176), with a made-up league: names open players, check marks
// pick, the bar stays in reach, and "Check it" fills the check.
//
//   npm run build:dashboard && node tests/e2e/trade-pick.e2e.mjs [screenshot-dir]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";
import { PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";
import { answerAll, rememberFirst } from "./league-answers.mjs";

const dashboard = join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard");
const shots = process.argv[2];
const CARD = ".otl-opened";

async function pick(browser, name, device, colorScheme, base) {
    const context = await contextWithStore(browser, { ...device, colorScheme });
    context.setDefaultTimeout(WAIT);
    const page = await context.newPage();
    await rememberFirst(page);
    await answerAll(page);
    await page.goto(`${base}league/#trade`);
    await page.getByRole("button", { name: "Teams", exact: true }).click();
    await page.locator(".otl-tgrid tbody tr").nth(1).getByRole("button").click();
    const card = page.locator(CARD);
    const theirs = card.locator('[data-side="theirs"] input');
    const mine = card.locator('[data-side="mine"] input');
    await mine.first().click();
    await theirs.first().click();
    const go = card.getByRole("button", { name: "Check it" });
    await go.waitFor();
    check(
        (await mine.first().isChecked()) && (await theirs.first().isChecked()),
        `${name}: both boxes are ticked`,
    );
    await still(page);
    const problems = await pageProblems(page, CARD, device);
    check(problems.length === 0, `${name}: ${problems.join("; ") || "no problems"}`);
    const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
    check(wide <= device.viewport.width, `${name}: nothing runs off the screen (${wide})`);
    // The bar is in reach, and nothing fixed lies over it, from the card's top.
    await card.locator("h3").first().scrollIntoViewIfNeeded();
    const covered = await go.evaluate((button) => {
        const box = button.getBoundingClientRect();
        const at = globalThis.document.elementFromPoint(
            box.left + box.width / 2,
            box.top + box.height / 2,
        );
        return !button.contains(at);
    });
    check(!covered, `${name}: "Check it" can be tapped where it stands`);
    if (shots) await page.screenshot({ path: join(shots, `pick-${name}.png`) });
    await go.click();
    await page.getByRole("button", { name: /^Back to .*'s players$/ }).waitFor();
    check(true, `${name}: the check opens filled, with the way back`);
    await context.close();
}

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(dashboard);
const base = `http://127.0.0.1:${files.address().port}/`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    const laptop = { viewport: { width: 1440, height: 900 } };
    const phone = { ...PHONE, viewport: { width: 390, height: 844 } };
    for (const [name, device, scheme] of [
        ["390-light", phone, "light"],
        ["390-dark", phone, "dark"],
        ["1440-light", laptop, "light"],
        ["1440-dark", laptop, "dark"],
        ["320-dark", { ...SMALL_PHONE, viewport: { width: 320, height: 700 } }, "dark"],
    ]) {
        await pick(browser, name, device, scheme, base);
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}
