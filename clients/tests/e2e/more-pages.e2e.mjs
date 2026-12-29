// Each League page under More comes as a script of its own, fetched when opened: each opens from
// the list and again after a reload, with its styles, and a script that doesn't arrive is
// recovered from.
//
//   npm run build:dashboard && node tests/e2e/more-pages.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";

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
/** Scripts of pages none of the ones above needs. */
const OTHERS = /\/assets\/(AllPlayers|WhosLeft|LeagueRules|WeeksAhead|RosterTab)-[\w-]+\.js$/;
const SCRIPT = /\/assets\/LuckTab-[\w-]+\.js$/;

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
        route.fulfill({ status: 503, json: { detail: "Not in this test." } }),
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
        () => (document.querySelector('style[data-later="more"]')?.textContent ?? "").length > 500,
    );
    await page.getByRole("heading", { level: 1, name }).waitFor();
    await page.getByText("Opening this page…").waitFor({ state: "detached" });
    return true;
}

try {
    for (const name of PAGES) {
        const { context, page, errors } = await onMore();
        const fetched = [];
        page.on("request", (request) => fetched.push(request.url()));
        await page.getByRole("button", { name, exact: true }).click();
        check(await opened(page, name), `${name}: opens from More, with its styles`);
        // Only the page opened: none of the others' code comes with it.
        const others = fetched.filter((url) => OTHERS.test(url));
        check(others.length === 0, `${name}: fetches no other page ${others.join(" ")}`);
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
            route.fulfill({ status: 503, json: { detail: "Not in this test." } }),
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
        // The reload it does by itself: the page's styles are already in by then, so the
        // title alone doesn't say the page's own code arrived.
        const reloaded = page.waitForEvent("load");
        await page.getByRole("button", { name: "Luck", exact: true }).click();
        if (trouble === "cut off") {
            await page.getByText(/We couldn.t load/).waitFor();
            check(loads === 1, "cut off: the app stays up, with no reload of its own");
            await page.getByRole("button", { name: "Try again" }).click();
        }
        await reloaded;
        check(await opened(page, "Luck"), `${trouble}: the page opens in the end`);
        check(loads === 2, `${trouble}: after one reload (${loads} loads)`);
        await context.close();
    }
    // Your own headlines arrive on the first open (issue #1963): no row moves or changes size.
    for (const [name, device] of [
        ["phone", PHONE],
        ["laptop", DESKTOP],
    ]) {
        const context = await browser.newContext(device);
        await context.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.guillotine.v1",
                JSON.stringify({ "sleeper:1180208371531350016": false }),
            );
        });
        await context.clock.setFixedTime("2026-10-07T18:00:00Z");
        let release = () => undefined;
        const held = new Promise((done) => (release = done));
        await context.route("**/api/v1/**", async (route) => {
            if (!route.request().url().includes("/transactions"))
                return route.fulfill({ status: 503, json: { detail: "Not in this test." } });
            await held;
            return route.fulfill({
                json: {
                    mine: 3,
                    moves: [],
                    teams: [],
                    weeksGraded: 4,
                    luck: {
                        teams: [
                            { team: 3, luck: -1.2, wins: 1, losses: 3, ties: 0, pointsFor: 400 },
                        ],
                    },
                    regret: { teams: [{ team: 3, regret: 37 }] },
                },
            });
        });
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await page.goto(`${base}/league/`);
        await page.getByRole("button", { name: "More", exact: true }).click();
        await page.getByRole("button", { name: "Lineup regret", exact: true }).waitFor();
        await page.waitForTimeout(500);
        const rows = () =>
            page.evaluate(() =>
                [...globalThis.document.querySelectorAll(".otl-menu button")].map((button) => {
                    const box = button.getBoundingClientRect();
                    return `${Math.round(box.top)}:${Math.round(box.height)}`;
                }),
            );
        const before = await rows();
        if (name === "phone") {
            // However many pages there are, More is at most two screens (issue #2536). The
            // league is a usual Sleeper one, so every page is on.
            const [list, screen] = await page.evaluate(() => [
                globalThis.document.querySelector(".otl-menu").getBoundingClientRect().height,
                globalThis.innerHeight,
            ]);
            check(
                list <= 2 * screen,
                `More is at most two screens (${list} of ${screen} a screen)`,
            );
        }
        release();
        await page.locator(".otl-menu-figure").nth(2).waitFor();
        const after = await rows();
        check(
            after.join() === before.join(),
            `${name}: no row moves when your headlines arrive (${before} then ${after})`,
        );
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
