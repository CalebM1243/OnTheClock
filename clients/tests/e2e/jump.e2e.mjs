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
    const button = page.getByRole("button", { name: "Search or ask", exact: true });
    await button.click();
    await still(page, true);
    const field = page.getByRole("combobox", { name: "Search or ask" });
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
    const tap = narrow.page.getByRole("button", { name: "Search or ask", exact: true });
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

    // A phone's two taps to every page: search and its link, or one tap at the foot (#2820).
    for (const width of [320, 390]) {
        const phone = await open(browser, { viewport: { width, height: 664 }, hasTouch: true });
        await phone.context.addInitScript(() =>
            globalThis.localStorage.setItem("ontheclock.front.signedin.v1", "1"),
        );
        await phone.page.goto(`${base}/stats/`, { waitUntil: "load" });
        const foot = phone.page.locator("footer.ot-sitefoot");
        const row = foot.locator("a:not([data-folds]), .ot-sitefoot-more");
        const tops = async () => {
            const boxes = await Promise.all((await row.all()).map((one) => one.boundingBox()));
            return boxes.map((box) => Math.round(box.y + box.height / 2));
        };
        const words = (await row.allTextContents()).join(", ");
        check(words === "Everything, Report a problem, More links", `the foot shows ${words}`);
        const one = await tops();
        check(Math.max(...one) - Math.min(...one) <= 2, `in one row at ${width} px (${one})`);
        const sizes = await row.evaluateAll((all) =>
            all.map((e) => globalThis.getComputedStyle(e).fontSize),
        );
        check(new Set(sizes).size === 1, `all in one size (${sizes})`);
        await phone.page.getByRole("button", { name: "Search or ask", exact: true }).tap();
        await still(phone.page, true);
        const link = phone.page.locator("a.ot-jump-all");
        check(await link.isVisible(), `search links to Everything at ${width} px`);
        check((await axeProblems(phone.page)).length === 0, "and the open box passes the rules");
        await phone.page.keyboard.type("li");
        check((await link.count()) === 0, "the link goes while something is typed");
        await phone.page.getByRole("combobox", { name: "Search or ask" }).fill("");
        // Large text, as the browser's own setting gives it.
        const devtools = await phone.context.newCDPSession(phone.page);
        await devtools.send("Page.setFontSizes", { fontSizes: { standard: 32 } });
        const inside = await link.evaluate((e) => {
            const box = e.closest("dialog").getBoundingClientRect();
            return (
                e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= box.right
            );
        });
        check(inside, `the link fits with large text at ${width} px`);
        const over = await phone.page.evaluate(() => {
            const { scrollWidth, clientWidth } = globalThis.document.documentElement;
            return scrollWidth - clientWidth;
        });
        check(over <= 0, `nothing runs off the side with large text (${over} px)`);
        await link.tap();
        await phone.page.waitForURL((url) => url.pathname.endsWith("/all/"), { timeout: WAIT });
        check(true, "the link goes to Everything");
        await phone.page.goto(`${base}/all/`, { waitUntil: "load" });
        const here = phone.page.locator('footer.ot-sitefoot a[aria-current="page"]');
        await here.waitFor({ timeout: WAIT });
        check((await here.textContent()) === "Everything", "whose foot marks it as this page");
        await phone.context.close();
    }
    const wide = await open(browser, WIDE);
    await wide.page.goto(`${base}/stats/`, { waitUntil: "load" });
    await ask(wide.page);
    await still(wide.page, true);
    check(!(await wide.page.locator("a.ot-jump-all").isVisible()), "a laptop draws no such link");
    await wide.context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
