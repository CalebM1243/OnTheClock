// The trending page (#2199) signed in, with a long list: at 320, 390 and 1440 px, dark and
// light, it fits, its controls are big enough and axe finds nothing; a tap opens the player.
// Made-up league and players; nothing reaches the internet.
// Run after `npm run build:dashboard`: `node tests/e2e/trending.e2e.mjs`.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const player = (i) => ({
    playerId: String(100 + i),
    name: i === 0 ? "Bartholomew Featherstonehaugh-Worthington" : `Player Number${i}`,
    position: ["QB", "RB", "WR", "TE", "K", "DEF"][i % 6],
    team: "KC",
    injury: i % 5 === 1 ? "Questionable" : null,
    count: 120_000 - i * 2900,
    opponent: "@ BUF",
    fact: i % 3 === 0 ? "Somebody Longname is on injured reserve" : null,
});
const LISTS = {
    hours: 24,
    week: 9,
    added: Array.from({ length: 40 }, (_, i) => player(i)),
    dropped: Array.from({ length: 8 }, (_, i) => player(i + 40)),
};
const LEAGUE = "900000000000000001";
const league = (id, name) => ({
    leagueId: id,
    name,
    season: "2026",
    status: "in_season",
    teams: 12,
    lastSeason: false,
    previousLeagueId: null,
    draftStart: null,
    draftId: null,
});

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);

async function open(device, colorScheme) {
    const context = await browser.newContext({ ...device, colorScheme, serviceWorkers: "block" });
    await context.route(/sleepercdn|espncdn/, (route) => route.abort());
    await context.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        const answer =
            path === "/api/v1/trending"
                ? LISTS
                : path === "/api/v1/trending/leagues"
                  ? {
                        leagues: [LEAGUE, "900000000000000002"].map((id) => ({
                            platform: "sleeper",
                            leagueId: id,
                            known: true,
                            free: ["100", "103"],
                            ids: {},
                        })),
                    }
                  : path.startsWith("/api/v1/sleeper/users/")
                    ? [
                          league(LEAGUE, "A league with a very long name of its own"),
                          league("900000000000000002", "Second league"),
                      ]
                    : null;
        return route.fulfill({
            status: answer === null ? 404 : 200,
            contentType: "application/json",
            body: JSON.stringify(answer ?? { detail: "Not found" }),
        });
    });
    await context.addInitScript((leagueId) => {
        const keep = (key, value) => globalThis.localStorage.setItem(key, JSON.stringify(value));
        keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
        keep("ontheclock.league.v1", { leagueId, username: "someone" });
    }, LEAGUE);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.goto(`${base}/trending/`);
    return page;
}

try {
    for (const [device, colorScheme] of [
        [SMALL_PHONE, "dark"],
        [PHONE, "light"],
        [DESKTOP, "dark"],
    ]) {
        const at = `trending at ${device.viewport.width} px, ${colorScheme}`;
        const page = await open(device, colorScheme);
        await page.getByText("Free in 2 of your 2 leagues").first().waitFor();
        const found = await pageProblems(page, "#app", device);
        check(found.length === 0, `${at}: it fits and axe finds nothing ${JSON.stringify(found)}`);
        if (process.env.OTC_SHOTS)
            await page.screenshot({
                path: join(process.env.OTC_SHOTS, `trending-${device.viewport.width}.png`),
            });
        await page.getByRole("button", { name: /^Player Number3, player details/ }).click();
        await page.locator("dialog.otv").waitFor();
        check(true, `${at}: a tap opens the player`);
        await page.context().close();
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
