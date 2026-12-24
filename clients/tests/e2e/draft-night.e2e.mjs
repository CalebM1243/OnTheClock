// The Draft page on draft night and after (issues #1314, #1315, #1313), in Chromium at
// 390 px: with two leagues, the one that drafts next is offered first and is in view, and
// its button follows that draft; after the draft the page leads to this week; a renewed
// league is offered. One amber button in each.
//
//   npm run build:dashboard && node tests/e2e/draft-night.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, layoutProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const NOW = new Date("2027-08-29T22:52:00Z");
const DAY = 86_400_000;
const FAMILY = "1180000000000000001";
const OFFICE = "1180000000000000002";
const NEW = "1290000000000000003";

const league = (leagueId, name, extra) => ({
    leagueId,
    name,
    teams: 12,
    guillotine: false,
    status: "pre_draft",
    draftId: leagueId === FAMILY ? "900001" : "900002",
    draftStart: null,
    season: "2027",
    previousLeagueId: null,
    ...extra,
});

async function visit(browser, base, { leagues, format }) {
    const context = await browser.newContext({
        ...PHONE,
        timezoneId: "America/Chicago",
        locale: "en-US",
    });
    const page = await context.newPage();
    await page.clock.setFixedTime(NOW);
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: false, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/users/me/leagues")) return route.fulfill({ json: leagues });
        if (url.includes("/format")) return route.fulfill({ json: format });
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        return route.fulfill({ json: [] });
    });
    await page.addInitScript(
        (saved) => {
            if (globalThis.localStorage.getItem("ontheclock.dashboard.v1") !== null) return;
            for (const [key, value] of Object.entries(saved))
                globalThis.localStorage.setItem(key, value);
        },
        {
            "ontheclock.dashboard.v1": JSON.stringify({
                token: "k".repeat(24),
                draftId: null,
                slots: {},
            }),
            "ontheclock.league.v1": JSON.stringify({
                leagueId: OFFICE,
                username: "me",
                name: "Office League",
            }),
        },
    );
    await page.goto(`${base}/`, { waitUntil: "load" });
    await page.locator(".otd-setup").waitFor({ timeout: WAIT });
    return { context, page };
}

/** How many buttons and button-like links wear the accent colour. */
const amber = (page) =>
    page.evaluate(() => {
        const probe = document.createElement("i");
        probe.style.background = "var(--ot-accent)";
        document.body.append(probe);
        const accent = globalThis.getComputedStyle(probe).backgroundColor;
        probe.remove();
        return [...document.querySelectorAll(".otd-setup button, .otd-setup a.ot-btn")].filter(
            (e) => globalThis.getComputedStyle(e).backgroundColor === accent,
        ).length;
    });

async function fits(page, what) {
    check((await amber(page)) === 1, `${what}: one amber button`);
    check(
        (await layoutProblems(page, ".otd-setup", PHONE.viewport.width)).length === 0,
        `${what}: nothing wider than the screen`,
    );
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    // Draft night, eight minutes before, the other league opened last.
    const night = await visit(browser, base, {
        leagues: [
            league(OFFICE, "Office League", { draftStart: NOW.getTime() + 7 * DAY }),
            league(FAMILY, "Family League", { draftStart: NOW.getTime() + 8 * 60_000 }),
        ],
        format: { status: "pre_draft", draftId: "900002", name: "Office League" },
    });
    const first = night.page.locator(".otd-next button").first();
    await first.waitFor({ timeout: WAIT });
    const words = await first.innerText();
    check(
        /Family League/.test(words) && /Today, 6:00 PM/.test(words),
        `tonight's draft comes first (${words})`,
    );
    const box = await first.boundingBox();
    check(box.y + box.height <= PHONE.viewport.height, "tonight's button is in view");
    await fits(night.page, "draft night");
    await first.click();
    await night.page.waitForFunction(
        () => JSON.parse(globalThis.localStorage.getItem("ontheclock.dashboard.v1")).draftId,
        null,
        { timeout: WAIT },
    );
    const followed = await night.page.evaluate(
        () => JSON.parse(globalThis.localStorage.getItem("ontheclock.dashboard.v1")).draftId,
    );
    check(followed === "900001", `the button follows tonight's draft (${followed})`);
    await night.context.close();

    // Drafted: the way to this week.
    const done = await visit(browser, base, {
        leagues: [league(OFFICE, "Office League", { status: "in_season" })],
        format: { status: "in_season", draftId: "900002", name: "Office League" },
    });
    await done.page.getByRole("link", { name: "See your week" }).waitFor({ timeout: WAIT });
    check(!(await done.page.locator(".ots-ready-line").count()), "drafted: no Get ready line");
    await fits(done.page, "drafted");
    await done.context.close();

    // Over and renewed: this year's league is offered, and a tap switches to it.
    const renewed = await visit(browser, base, {
        leagues: [league(NEW, "Office League", { status: "in_season", previousLeagueId: OFFICE })],
        format: { status: "complete", draftId: "900002", name: "Office League" },
    });
    const go = renewed.page.getByRole("button", { name: "Go to this year's league" });
    await go.waitFor({ timeout: WAIT });
    await fits(renewed.page, "renewed");
    await go.click();
    await renewed.page.waitForFunction(
        (id) => JSON.parse(globalThis.localStorage.getItem("ontheclock.league.v1")).leagueId === id,
        NEW,
        { timeout: WAIT },
    );
    check(true, "the tap chose this year's league");
    await renewed.context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
