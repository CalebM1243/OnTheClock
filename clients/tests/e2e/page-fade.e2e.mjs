// Going from one page to the next fades (issue #1503), looked at in Chromium on the built
// pages: League to Draft runs a transition, a person who asked for less motion gets none, and
// a live draft is never faded into.
//
//   npm run build:dashboard && node tests/e2e/page-fade.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WIDE = { viewport: { width: 1366, height: 768 } };

/** Runs before each page's own scripts: what became of the fade into this page. */
function watch() {
    globalThis.addEventListener("pagereveal", (event) => {
        if (!event.viewTransition) {
            globalThis.fade = "none";
            return;
        }
        // The bottom bar holds still through the fade: it is named while one runs.
        event.viewTransition.ready.then(
            () => {
                const bar = globalThis.document.querySelector(".ot-bar");
                globalThis.barName = bar && globalThis.getComputedStyle(bar).viewTransitionName;
                globalThis.fade = "ran";
            },
            () => (globalThis.fade = "skipped"),
        );
    });
}

async function open(browser, view) {
    const context = await browser.newContext({ ...view, serviceWorkers: "block" });
    const page = await context.newPage();
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
    await page.addInitScript(watch);
    return { context, page };
}

/** Follows a link to `path` from the page open now, as a tap does. */
async function go(page, path) {
    await page.evaluate((to) => {
        const link = globalThis.document.createElement("a");
        link.href = to;
        globalThis.document.body.append(link);
        link.click();
    }, path);
    await page.waitForURL((url) => url.pathname + url.search === path, { timeout: WAIT });
    await page.waitForFunction(() => globalThis.fade !== undefined, null, { timeout: WAIT });
    return page.evaluate(() => globalThis.fade);
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const [size, view] of [
        ["phone", PHONE],
        ["laptop", WIDE],
    ]) {
        const moving = await open(browser, view);
        await moving.page.goto(`${base}/league/`, { waitUntil: "load" });
        const there = await go(moving.page, "/");
        check(there === "ran", `${size}: League to Draft fades (${there})`);
        const back = await go(moving.page, "/league/");
        check(back === "ran", `${size}: Draft to League fades (${back})`);
        if (size === "phone") {
            const held = await moving.page.evaluate(() => globalThis.barName);
            check(held === "ot-bar", `phone: the bottom bar is named during the fade (${held})`);
            await moving.page.waitForFunction(
                () => !globalThis.document.documentElement.hasAttribute("data-fading"),
                null,
                { timeout: WAIT },
            );
        }
        const live = await go(moving.page, "/?draft=123456789012345678");
        check(live !== "ran", `${size}: no fade into a live draft (${live})`);
        await moving.context.close();

        const still = await open(browser, { ...view, reducedMotion: "reduce" });
        await still.page.goto(`${base}/league/`, { waitUntil: "load" });
        const none = await go(still.page, "/");
        check(none === "none", `${size}: no fade with reduced motion (${none})`);
        await still.context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
