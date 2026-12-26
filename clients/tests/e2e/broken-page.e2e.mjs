// A page that breaks (issue #1345): a made-up ESPN league whose answer makes the Lineup tab
// throw. The block shows under working tabs, another tab opens, one report arrives, and it
// holds nothing about the league.
//
//   npm run build:dashboard && node tests/e2e/broken-page.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const site = mkdtempSync(join(tmpdir(), "otc-broken-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
// The server falls back to this for a path that is no file; without it, one stray request
// ends the run.
writeFileSync(join(site, "index.html"), "");

const LEAGUE = "7770001";
// Every field the page checks, with a list that holds nothing where a player should be.
const BAD_LINEUP = {
    week: 6,
    team: "Little Lambs",
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: false,
    oddsSet: 0.5,
    oddsBest: 0.5,
    oddsIfTheyFix: null,
    pointsSet: 100,
    pointsBest: 100,
    weeklySource: "sleeper",
    opponentPoints: 100,
    holes: [],
    changes: [null],
    upside: null,
    closeCalls: [],
    best: [null],
    projectionsAt: "2026-12-27T15:50:00Z",
    rainPending: false,
};

const server = await serve(site);
const address = `http://127.0.0.1:${server.address().port}/app/league/`;
const browser = await launchBrowser();
const shots = process.env.OTC_SHOTS;

async function open(options, theme) {
    const context = await browser.newContext({ ...options, colorScheme: theme });
    const page = await context.newPage();
    const sent = [];
    await page.addInitScript((league) => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "made-up-key-0123456789" }),
        );
        store.setItem("ontheclock.league.platform.v1", "espn");
        store.setItem("ontheclock.league.espn.v1", league);
    }, LEAGUE);
    await page.route("**/api/**", (route) => {
        const url = route.request().url();
        if (url.endsWith("/api/v1/page-errors")) {
            sent.push(route.request().postDataJSON());
            return route.fulfill({ status: 204 });
        }
        if (url.endsWith("/api/v1/espn/leagues"))
            return route.fulfill({
                json: [{ leagueId: LEAGUE, season: 2026, readAt: new Date().toISOString() }],
            });
        if (url.includes("/lineup")) return route.fulfill({ json: BAD_LINEUP });
        return route.fulfill({ status: 404, json: {} });
    });
    await page.route("**/auth/me", (route) => route.fulfill({ json: { signedIn: false } }));
    await page.goto(address); // This week reads the lineup, so it is the first to break
    await page.getByText(/ stopped working$/).waitFor(WAIT);
    return { context, page, sent };
}

try {
    for (const [name, options] of [
        ["390", PHONE],
        ["1366", { viewport: { width: 1366, height: 800 } }],
    ]) {
        for (const theme of ["dark", "light"]) {
            const { context, page } = await open(options, theme);
            if (shots) await page.screenshot({ path: join(shots, `after-${name}-${theme}.png`) });
            await context.close();
        }
    }
    const small = await open({ ...SMALL_PHONE, viewport: { width: 320, height: 700 } }, "dark");
    check(
        await small.page.evaluate(() => document.documentElement.scrollWidth <= 320),
        "no sideways scroll at 320 px",
    );
    await small.context.close();

    const { context, page, sent } = await open(DESKTOP, "dark");
    check(await page.getByRole("button", { name: "Reload" }).isVisible(), "Reload is offered");
    check(sent.length === 1, `one report arrives (${sent.length})`);
    check(
        sent[0].page === "league-week" &&
            sent[0].places.every((p) => /^[\w.-]+\.js:\d+:\d+$/.test(p)),
        `it names the tab and our own files: ${JSON.stringify(sent[0])}`,
    );
    check(
        !/7770001|Lambs|made-up|127\.0\.0\.1/.test(JSON.stringify(sent)),
        "nothing about the league",
    );
    await page.getByRole("button", { name: "Lineup", exact: true }).click(WAIT);
    await page.getByText(/ stopped working$/).waitFor(WAIT);
    check(sent.length === 1, "one report a page view");
    await page.getByRole("button", { name: "Waivers", exact: true }).click(WAIT);
    await page.getByRole("heading", { name: "Waivers" }).first().waitFor(WAIT);
    check(
        (await page.getByText(/ stopped working$/).count()) === 0,
        "another tab opens without the block",
    );
    await context.close();
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
