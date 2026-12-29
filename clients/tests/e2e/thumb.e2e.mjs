// The League page under a thumb: a sideways drag carries the open tab along and opens the one
// beside it, a short or downward one changes nothing, the row's ends hold, a page under More
// drags back to the list, and a pull down at the top reads the page again. With less motion
// asked for the tab still changes and nothing moves. The bars are glass where the browser can blur.
//
//   npm run build:dashboard && node tests/e2e/thumb.e2e.mjs
//   OTC_ENGINE=webkit node tests/e2e/thumb.e2e.mjs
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

/** One touch event on what lies at the point, as a finger sends it. */
const touch = (page, type, x, y) =>
    page.evaluate(
        ([kind, px, py]) => {
            const target = document.elementFromPoint(px, py) ?? document.body;
            const event = new Event(kind, { bubbles: true, cancelable: true });
            const at = { clientX: px, clientY: py };
            Object.defineProperty(event, "touches", { value: kind === "touchend" ? [] : [at] });
            (kind === "touchend"
                ? document.querySelector(".ots-frame[data-view]")
                : target
            ).dispatchEvent(event);
        },
        [type, x, y],
    );
/** A finger down at `from`, across to `to` in steps of real time, held there. */
async function across(page, from, to, y = 380) {
    await touch(page, "touchstart", from, y);
    for (let i = 1; i <= 8; i += 1) {
        await touch(page, "touchmove", from + ((to - from) * i) / 8, y + 1);
        await page.waitForTimeout(12);
    }
}
const lift = (page) => touch(page, "touchend", 0, 0);
const view = (page) => page.locator(".ots-frame[data-view]").getAttribute("data-view");
/** The first part under the tab row: how far it is moved, and what is still moving. */
const moved = (page) =>
    page.evaluate(() => {
        const row = document.querySelector(".ots-frame[data-view] > .otl-stick");
        let part = row.nextElementSibling;
        if (globalThis.getComputedStyle(part).display === "contents") part = part.firstElementChild;
        return {
            by: Math.round(part.getBoundingClientRect().left - row.getBoundingClientRect().left),
            wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            leaving: document.querySelectorAll(".otl-leaving").length,
            moving: document
                .getAnimations()
                .filter((one) => one.effect?.getKeyframes().some((k) => "translate" in k)).length,
        };
    });
const still = async (page) => {
    await page.waitForFunction(() => document.querySelector(".otl-leaving") === null);
    await settled(page);
};

const site = await serve(join(root, "dist/dashboard"));
const browser = await launchBrowser();
try {
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    let reads = 0;
    page.on("request", (request) => {
        if (new URL(request.url()).pathname.endsWith("/lineup")) reads += 1;
    });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.goto(`http://127.0.0.1:${site.address().port}/league/`);
    await page.locator(".ot-tabbar").waitFor();
    await settled(page);
    const rest = await moved(page);

    await across(page, 320, 150);
    const held = await moved(page);
    check(
        held.by - rest.by === -170,
        `the tab follows the finger (moved ${held.by - rest.by} px for 170)`,
    );
    check(held.wide <= 0, "a tab carried aside doesn't make the page scroll sideways");
    // Read in the same breath as the finger lifts: the old tab is gone after 240 ms, which a
    // slow machine can spend on the way to the next question.
    const going = await page.evaluate(() => {
        document
            .querySelector(".ots-frame[data-view]")
            .dispatchEvent(
                Object.assign(new Event("touchend", { bubbles: true }), { touches: [] }),
            );
        return {
            leaving: document.querySelectorAll(".otl-leaving").length,
            moving: document
                .getAnimations()
                .filter((one) => one.effect?.getKeyframes().some((k) => "translate" in k)).length,
        };
    });
    check((await view(page)) === "lineup", "let go past a quarter of the way, the next tab opens");
    check(going.leaving === 1 && going.moving > 0, "the old tab leaves as the new one comes in");
    await still(page);
    const after = await moved(page);
    check(
        after.by === rest.by && after.leaving === 0,
        "and both come to rest, with nothing left behind",
    );

    await across(page, 320, 280);
    await lift(page);
    await still(page);
    check((await view(page)) === "lineup", "a short drag springs back");

    await touch(page, "touchstart", 200, 300);
    await touch(page, "touchmove", 190, 340);
    await touch(page, "touchmove", 60, 420);
    await lift(page);
    check((await view(page)) === "lineup", "a downward move stays the page's own");

    await across(page, 10, 300);
    await lift(page);
    check((await view(page)) === "lineup", "a drag from the screen's edge is left to the phone");

    for (const next of ["waivers", "trade", "more", "more"]) {
        // Lower down: on Trades a search box lies at the usual height, and a field keeps its touches.
        await across(page, 330, 120, 520);
        await lift(page);
        await still(page);
        check((await view(page)) === next, `a drag left leads to "${next}"`);
    }
    await page.locator(".otl-menu:not(.otl-off *) li button").first().tap();
    await still(page);
    const under = await view(page);
    check(under !== "more", "a page under More is open");
    await across(page, 120, 330);
    await lift(page);
    await still(page);
    check((await view(page)) === "more", "a drag right on it leads back to the More list");
    await page.goBack();
    await still(page);
    check(
        (await view(page)) === under,
        "and Back returns to the page: a drag is a step in the history",
    );

    // Less motion: the tab changes, nothing is carried.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.locator(".ot-tabbar").getByRole("button", { name: "Lineup", exact: true }).tap();
    await still(page);
    await across(page, 320, 150);
    const calm = await moved(page);
    check(
        calm.by === rest.by,
        "with less motion asked for, the tab stays in place under the finger",
    );
    await lift(page);
    check((await view(page)) === "waivers", "and still opens the next tab");
    check((await moved(page)).moving === 0, "without anything sliding");

    // Pull down at the top.
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.locator(".ot-tabbar").getByRole("button", { name: "Lineup", exact: true }).tap();
    await still(page);
    const before = reads;
    await touch(page, "touchstart", 200, 200);
    for (const y of [215, 260, 300, 350, 400]) await touch(page, "touchmove", 201, y);
    const mark = page.locator(".otl-pull");
    check(
        (await mark.getAttribute("data-state")) === "armed",
        "a pull down brings the mark down until it is armed",
    );
    await lift(page);
    await page.waitForFunction(
        () => document.querySelector(".otl-pull")?.getAttribute("data-state") === "done",
    );
    check(reads > before, "letting go reads the page's answer again");
    await page.waitForFunction(
        () => !document.querySelector(".otl-pull")?.hasAttribute("data-state"),
    );
    check((await view(page)) === "lineup", "and the page stays where it was");

    // Glass: the bottom bar and the stuck tab row blur what passes under them.
    const glass = (selector) =>
        page.evaluate((one) => {
            const style = globalThis.getComputedStyle(document.querySelector(one));
            return style.backdropFilter ?? style.webkitBackdropFilter ?? "none";
        }, selector);
    check((await glass(".ot-bar")).includes("blur"), "the bottom bar blurs the page under it");
    // A bar that keeps its page-fade name cannot blur anything: the name is for the fade only.
    const named = await page.evaluate(
        () =>
            globalThis.getComputedStyle(globalThis.document.querySelector(".ot-bar"))
                .viewTransitionName,
    );
    check(named === "none" || named === undefined, `the bar has no fade name at rest (${named})`);
    await page.evaluate(() => globalThis.scrollTo(0, 400));
    await page.locator(".otl-stick[data-stuck]").waitFor();
    check((await glass(".otl-stick")).includes("blur"), "and so does the stuck tab row");
    await page.emulateMedia({ forcedColors: "active" });
    check(!(await glass(".ot-bar")).includes("blur"), "a contrast theme gets solid bars");
    await context.close();
} finally {
    await browser.close();
    site.close();
}
console.log("e2e: passed");
