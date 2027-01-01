// A job that is done leaves the list and what stood under it moves up into its place, while the
// button that is stuck to the foot of the screen stays where it is; and reading again moves
// nothing at all.
//
//   npm run build:dashboard && node tests/e2e/job-done.e2e.mjs
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import * as made from "./league-fixture.mjs";
import { PHONES, phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS;
const watchdog = setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000);

/** From now on each movement stands still a third of the way, to be looked at. */
const holdMoves = (page) =>
    page.addInitScript(() => {
        const real = globalThis.Element.prototype.animate;
        globalThis.held = [];
        globalThis.Element.prototype.animate = function (...how) {
            const one = real.apply(this, how);
            one.pause();
            one.currentTime = 70;
            globalThis.held.push(one);
            return one;
        };
    });

/** Where the things on the open tab stand. */
const placesOf = (page) =>
    page.evaluate(() =>
        [...document.querySelectorAll(".ots-frame :is(h2, h3, li, section, .otl-go)")]
            .filter((one) => one.checkVisibility() && one.closest("details") === null)
            .map((one) => Math.round(one.getBoundingClientRect().top)),
    );
const topOf = (page, what) =>
    page.evaluate((what) => document.querySelector(what).getBoundingClientRect().top, what);
const letGo = (page) =>
    page.evaluate(() => globalThis.held.splice(0).forEach((one) => one.finish()));

/** Answers that wait for `release` once `hold` was called, and lose the first move with it. */
async function answers(page) {
    let waiting = null;
    let release = () => undefined;
    let first = 0;
    await page.route("**/api/v1/**", async (route) => {
        const { pathname } = new URL(route.request().url());
        const kind = ["/lineup", "/waivers"].find((end) => pathname.endsWith(end));
        if (kind === undefined) return route.fallback();
        if (waiting !== null) await waiting;
        const advice = kind === "/lineup" ? made.lineupAdvice() : made.waiverAdvice();
        if (kind === "/waivers") advice.moves = advice.moves.slice(first);
        return route.fulfill({ json: advice });
    });
    return {
        hold: () => (waiting = new Promise((resolve) => (release = resolve))),
        release: () => {
            first = 1;
            waiting = null;
            release();
        },
    };
}

/** Presses Refresh in the tab's closed fold (This week has none: it reads when the network is
 * back), and waits until the page says that it is reading. */
async function readAgain(page) {
    await page.evaluate(() => {
        const all = [...document.querySelectorAll("button")];
        const refresh = all.find((one) => one.textContent === "Refresh");
        if (refresh !== undefined) return refresh.click();
        const real = Date.now;
        Date.now = () => real() + 180_000;
        globalThis.dispatchEvent(new Event("online"));
    });
    await page.locator(".otl-since", { hasText: "checking for news" }).waitFor({
        state: "attached",
    });
}

async function open(browser, url, settings, tab) {
    const context = await phone(browser, settings);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await holdMoves(page);
    const server = await answers(page);
    await page.goto(url);
    await settled(page);
    await page.getByRole("button", { name: tab, exact: true }).first().click();
    await settled(page);
    await letGo(page);
    return { context, page, server };
}

const SCREENS = {
    ...PHONES,
    // A phone whose browser bars are folded: the first move ends above the button, even under
    // a note about the injured reserve, so the button is in view from the start.
    "390 px, tall": { ...PHONES["390 px"], viewport: { width: 390, height: 720 } },
    "1366 px": { viewport: { width: 1366, height: 800 } },
};

/** The first move goes: the next one is carried up, and the button in view stays. */
async function firstMoveGoes(page, name) {
    await page.waitForFunction(() =>
        globalThis.held.some((one) => one.effect.target.matches("[data-row]")),
    );
    await page.waitForTimeout(150); // long enough for the button to come loose
    const [row, button] = [await topOf(page, "[data-row]"), await topOf(page, ".otl-go")];
    const stuck = (await page.locator('.otl-go[data-sticking="true"]').count()) > 0;
    if (SHOTS) await page.screenshot({ path: join(SHOTS, `job-done-${name}.png`) });
    await letGo(page);
    await page.waitForTimeout(150);
    check(row > (await topOf(page, "[data-row]")), `${name}: the next move is on its way up`);
    const after = await topOf(page, ".otl-go");
    // On a laptop, and where the first move ended below it, it stood in its place in the list
    // and may only come into view now.
    if (!stuck) return false;
    check(
        Math.abs(button - after) <= 1,
        `${name}: the button in view stays there (${button}, ${after})`,
    );
    return true;
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
try {
    let inView = 0;
    const url = `http://127.0.0.1:${site.address().port}/league/`;
    for (const [width, settings] of Object.entries(SCREENS))
        for (const tab of ["This week", "Lineup", "Waivers"]) {
            const name = `${tab}, ${width}`;
            const { context, page, server } = await open(browser, url, settings, tab);
            const before = await placesOf(page);
            server.hold();
            await readAgain(page);
            const reading = await placesOf(page);
            const gone = before.findIndex((top, i) => top !== reading[i]);
            check(
                gone < 0 && before.length === reading.length,
                `${name}: reading again moves nothing${gone < 0 ? "" : ` (${before[gone]} to ${reading[gone]})`}`,
            );
            server.release();
            if (tab === "Waivers" && (await firstMoveGoes(page, name))) inView += 1;
            await context.close();
        }
    check(inView > 0, `the button was in view on ${inView} of the screens`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
}
