// Sheets on a phone, by touch: after a tap no focus ring stands around what the page moved the
// focus to (Safari takes a moved focus for the keyboard's; Chromium does not), a key brings
// the ring back, and Back closes the list of leagues and the share sheet, never the page under them.
//
//   npm run build:dashboard && node tests/e2e/sheets-by-touch.e2e.mjs
//   OTC_ENGINE=webkit node tests/e2e/sheets-by-touch.e2e.mjs
//
// Made-up league; nothing reaches the internet. The whole run is stopped after a minute.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { PHONES, phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000).unref();

/** The ring around what has the focus, or around its stretched box. */
const ring = (page) =>
    page.evaluate(() => {
        const at = document.activeElement;
        return [null, "::after"].some(
            (part) => globalThis.getComputedStyle(at, part).outlineStyle !== "none",
        );
    });
const title = (page) => page.locator("h1").first().textContent();
/** Until the sheet is up, or gone, and still. */
const still = (page, open) =>
    page.waitForFunction((wanted) => {
        const dialog = document.querySelector("dialog[open]");
        return (dialog !== null) === wanted && (dialog?.getAnimations() ?? []).length === 0;
    }, open);

const site = await serve(join(root, "dist/dashboard"));
const browser = await launchBrowser();
try {
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.goto(`http://127.0.0.1:${site.address().port}/league/`);
    const tabs = page.getByRole("group", { name: "Section" });
    // Until the list's own script is here (more-loader.tsx).
    await settled(page);
    await page.waitForTimeout(2000);

    await page.getByRole("button", { name: "Switch league" }).tap();
    await still(page, true);
    check(!(await ring(page)), "no ring in the list of leagues opened by a tap");
    await page.keyboard.press("Tab");
    check(await ring(page), "a key brings the ring back");
    await page.getByRole("button", { name: "Close", exact: true }).tap();
    await still(page, false);
    check(!(await ring(page)), "no ring around Switch league once the list is closed by a tap");

    await tabs.getByRole("button", { name: "More", exact: true }).tap();
    await page.getByRole("button", { name: /^Playoff odds/ }).tap();
    await page.getByRole("button", { name: "Share", exact: true }).tap();
    await still(page, true);
    const top = await page.locator("dialog[open]").evaluate((d) => d.getBoundingClientRect().top);
    check(top >= 0, "the share sheet's head is on the screen");
    check(!(await ring(page)), "no ring in the share sheet");
    await page.goBack();
    await still(page, false);
    check((await title(page)) === "Playoff odds", "Back closes the share sheet, not the page");
    await page.goBack();
    await page.waitForFunction(() => document.querySelector("h1").textContent === "More");
    check(true, "and Back again goes back a page");
    console.log("e2e: passed");
} finally {
    await browser.close();
    site.close();
}
