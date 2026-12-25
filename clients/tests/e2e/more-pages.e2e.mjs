// The League pages under More come as one extra script (issue #1072): each one opens from
// the list and again after a reload, with its styles, and a script that doesn't arrive is
// recovered from.
//
//   npm run build:dashboard && node tests/e2e/more-pages.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const PAGES = [
    "Playoff odds",
    "Power rankings",
    "Luck",
    "Rivalries",
    "Trades and pickups",
    "What if",
    "Lineup regret",
    "Season recap",
    "Managers",
    "Draft vs reality",
];
const SCRIPT = /\/assets\/more-pages-[\w-]+\.js$/;

const root = fileURLToPath(new URL("../..", import.meta.url));
const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;

/** A phone on the League page with a Sleeper league chosen, the More list open. */
async function onMore() {
    const context = await browser.newContext(PHONE);
    await context.addInitScript(() => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        globalThis.localStorage.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
        );
    });
    await context.route("**/api/v1/**", (route) =>
        route.fulfill({ status: 404, json: { detail: "Not in this test." } }),
    );
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${base}/league/`);
    await page.getByRole("button", { name: "More", exact: true }).click();
    return { context, page, errors };
}

/** Waits until the page's own code has taken the loading line's place, styles and all.
 * It waits across a reload. */
async function opened(page, name) {
    await page.waitForFunction(
        () => (document.querySelector("style[data-more-pages]")?.textContent ?? "").length > 500,
    );
    await page.getByRole("heading", { level: 1, name }).waitFor();
    await page.getByText("Opening this page…").waitFor({ state: "detached" });
    return true;
}

try {
    for (const name of PAGES) {
        const { context, page, errors } = await onMore();
        await page.getByRole("button", { name, exact: true }).click();
        check(await opened(page, name), `${name}: opens from More, with its styles`);
        await page.reload();
        check(await opened(page, name), `${name}: opens again after a reload`);
        check(errors.length === 0, `${name}: no page errors ${errors.join("; ")}`);
        await context.close();
    }

    // A script that doesn't arrive: gone after an update, or cut off by a weak signal.
    for (const trouble of ["gone", "cut off"]) {
        const context = await browser.newContext(PHONE);
        let loads = 0;
        await context.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await context.route("**/api/v1/**", (route) =>
            route.fulfill({ status: 404, json: { detail: "Not in this test." } }),
        );
        await context.route(SCRIPT, (route) => {
            // Every fetch fails until the page has been loaded again.
            if (loads > 1) return route.continue();
            return trouble === "gone" ? route.fulfill({ status: 404 }) : route.abort();
        });
        let probes = trouble === "cut off" ? 1 : 0;
        await context.route(`${base}/league/`, (route) => {
            if (route.request().resourceType() === "document") loads += 1;
            else if (probes-- > 0) return route.abort();
            return route.continue();
        });
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await page.goto(`${base}/league/`);
        await page.getByRole("button", { name: "More", exact: true }).click();
        await page.getByRole("button", { name: "Luck", exact: true }).click();
        if (trouble === "cut off") {
            await page.getByText("This page didn't load.").waitFor();
            check(loads === 1, "cut off: the app stays up, with no reload of its own");
            await page.getByRole("button", { name: "Try again" }).click();
        }
        check(await opened(page, "Luck"), `${trouble}: the page opens in the end`);
        check(loads === 2, `${trouble}: after one reload (${loads} loads)`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
