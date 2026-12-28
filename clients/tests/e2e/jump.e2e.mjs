// Site search on the built pages, in Chromium: the menu's button (a phone keeps it in its
// header) and Ctrl+K open it with the
// cursor in its field, typing narrows the list, Enter goes there, Escape closes it and gives
// the focus back, and a person who asked for less motion sees nothing move.
//
//   npm run build:dashboard && node tests/e2e/jump.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WIDE = { viewport: { width: 1366, height: 768 } };
setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000).unref();

async function open(browser, view) {
    const context = await browser.newContext({ ...view, serviceWorkers: "block" });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
    return { context, page };
}

/** Until the box is up, or gone, and still. */
const still = (page, shown) =>
    page.waitForFunction((wanted) => {
        const box = globalThis.document.querySelector("dialog.ot-jump");
        const up = box !== null && box.open && !box.hasAttribute("data-leaving");
        return up === wanted && (box?.getAnimations() ?? []).length === 0;
    }, shown);
/** Ctrl+K once the page's own script listens for it (a fresh page needs a moment). */
async function ask(page) {
    for (let tries = 0; tries < 20; tries += 1) {
        await page.keyboard.press("Control+k");
        if ((await page.locator("dialog.ot-jump").count()) > 0) return;
        await page.waitForTimeout(250);
    }
}
const rows = (page) => page.locator("dialog.ot-jump [role=option]");
const marked = (page) => page.locator('dialog.ot-jump [aria-selected="true"] b').textContent();

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    const { context, page } = await open(browser, WIDE);
    await page.goto(`${base}/stats/`, { waitUntil: "load" });
    const button = page.getByRole("button", { name: "Search", exact: true });
    await button.click();
    await still(page, true);
    const field = page.getByRole("combobox", { name: "Where to?" });
    check(
        await field.evaluate((e) => e === globalThis.document.activeElement),
        "the cursor is in the field",
    );
    check((await rows(page).count()) > 25, "every place is listed before anything is typed");
    check((await axeProblems(page)).length === 0, "the open box passes the accessibility rules");

    await page.keyboard.type("strongest");
    check((await marked(page)) === "Power rankings", "another word for a place finds it");
    await field.fill("li");
    check((await marked(page)) === "Lineup", "a name that starts with the letters comes first");
    await page.keyboard.press("ArrowDown");
    check((await marked(page)) !== "Lineup", "the arrow keys move the mark");

    await page.keyboard.press("Escape");
    await still(page, false);
    check((await page.locator("dialog.ot-jump").count()) === 0, "Escape closes the box");
    check(
        await button.evaluate((e) => e === globalThis.document.activeElement),
        "and the focus is back on the button",
    );

    await page.keyboard.press("Control+k");
    await still(page, true);
    await page.keyboard.press("Control+k");
    check((await page.locator("dialog.ot-jump").count()) === 1, "Ctrl+K opens it, once");
    await page.mouse.click(20, 400);
    await still(page, false);
    check((await page.locator("dialog.ot-jump").count()) === 0, "a click beside the box closes it");

    await page.keyboard.press("/");
    await still(page, true);
    await page.keyboard.type("board");
    await page.keyboard.press("Enter");
    await page.waitForURL((url) => url.pathname.endsWith("/board/"), { timeout: WAIT });
    check(true, "Enter goes to the marked page");

    // The pages are served without their /app/ folder here, so start again from a real one.
    await page.goto(`${base}/stats/`, { waitUntil: "load" });

    await ask(page);
    await still(page, true);
    await page.keyboard.type("waivers");
    await rows(page).first().click();
    await page.waitForURL((url) => url.pathname.endsWith("/league/"), { timeout: WAIT });
    check(true, "a click on a League tab goes to the League page");
    await context.close();

    const calm = await open(browser, { ...WIDE, reducedMotion: "reduce" });
    await calm.page.goto(`${base}/stats/`, { waitUntil: "load" });
    await ask(calm.page);
    await calm.page.waitForSelector("dialog.ot-jump[open]");
    const moving = await calm.page.evaluate(
        () => globalThis.document.querySelector("dialog.ot-jump").getAnimations().length,
    );
    check(moving === 0, "nothing moves for a person who asked for less motion");
    await calm.context.close();

    const narrow = await open(browser, { viewport: { width: 390, height: 664 }, hasTouch: true });
    await narrow.page.goto(`${base}/stats/`, { waitUntil: "load" });
    const tap = narrow.page.getByRole("button", { name: "Search", exact: true });
    const size = await tap.boundingBox();
    check(
        size !== null && size.width >= 44 && size.height >= 44 && size.x + size.width <= 390,
        "a phone has a Search button in its header, big enough for a thumb",
    );
    check(
        await narrow.page.evaluate(() =>
            [
                ...globalThis.document.querySelectorAll(
                    ".ot-sitenav > :not(.ot-jump-open, .ot-help)",
                ),
            ].every((part) => part.getClientRects().length === 0),
        ),
        "and nothing else of the laptop's menu",
    );
    await tap.tap();
    await still(narrow.page, true);
    const fits = await narrow.page.evaluate(() => {
        const box = globalThis.document.querySelector("dialog.ot-jump").getBoundingClientRect();
        return (
            box.left >= 0 &&
            box.right <= globalThis.innerWidth &&
            box.bottom <= globalThis.innerHeight
        );
    });
    check(fits, "the box fits a phone's screen");
    await narrow.context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
