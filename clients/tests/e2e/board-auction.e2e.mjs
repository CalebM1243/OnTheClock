// An auction league's Board leads with the price (issue #3003): at 320, 390 and 1440 px the
// widest price fits with no sideways scroll, the rows don't move when the prices arrive, and a
// second visit shows them at once.
//
//   npm run build:dashboard && node tests/e2e/board-auction.e2e.mjs [folder for pictures]
//
/* global localStorage -- the functions given to the browser. */
// Made-up players; nothing reaches the internet. The whole run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";
import { answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const pictures = process.argv[2];
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const PLAYERS = Array.from({ length: 30 }, (_, i) => ({
    playerId: `sleeper:${i + 1}`,
    name: i === 1 ? "Bartholomew Vanterpool-Ashgrove" : `Made Up${i + 1}`,
    position: ["RB", "WR", "QB", "TE"][i % 4],
    team: i % 3 ? "KC" : "BUF",
    points: 320 - i * 4,
    value: 160 - i * 4,
    valueRank: i + 1,
    overallTier: 1 + Math.floor(i / 8),
    positionTier: 1 + Math.floor(i / 8),
    adp: i + 1,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: 9,
}));
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: { RB: 150 },
    players: PLAYERS,
};
const SHEET = {
    snapshot: {},
    advice: { advice: { auction: { budgetLeft: 200, options: [] } } },
    board: PLAYERS.map((p, i) => ({
        playerId: p.playerId,
        name: p.name,
        position: p.position,
        nflTeam: p.team,
        value: p.value,
        points: p.points,
        price: Math.max(1, 104 - i * 4),
        bidUpTo: Math.max(1, 128 - i * 5),
        adp: null,
    })),
};

const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);
const json = (body) => ({ contentType: "application/json", body: JSON.stringify(body) });
/** Where each of the first rows stands, and how tall it is. */
const rows = (page) =>
    page.evaluate(() =>
        [...document.querySelectorAll(".otb-row, .otb-side-row")].slice(0, 8).map((row) => {
            const box = row.getBoundingClientRect();
            return `${Math.round(box.top)}+${Math.round(box.height)}`;
        }),
    );

for (const [width, colorScheme] of [
    [320, "light"],
    [320, "dark"],
    [390, "light"],
    [390, "dark"],
    [1440, "light"],
    [1440, "dark"],
]) {
    const phone = width < 700;
    const context = await browser.newContext({
        viewport: { width, height: phone ? 780 : 900 },
        hasTouch: phone,
        isMobile: phone,
        colorScheme,
        serviceWorkers: "block",
    });
    await context.addInitScript(() => {
        localStorage.setItem(
            "ontheclock.setup.v1",
            JSON.stringify({ teams: 12, auction: true, budget: 200 }),
        );
        localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "made-up-token-0123456789" }),
        );
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.route("**/api/v1/board?**", (route) => route.fulfill(json(BOARD)));
    let arrive;
    let held = new Promise((done) => (arrive = done));
    await page.route("**/api/v1/sheet?*", async (route) => {
        await held;
        await route.fulfill(json(SHEET));
    });
    const what = `${width} ${colorScheme}`;
    await page.goto(`${base}/app/board/`);
    await page.getByText("Made Up1", { exact: true }).first().waitFor();
    await page.getByRole("button", { name: "Bargains" }).first().waitFor();
    await page.evaluate(() => document.fonts.ready);
    const before = await rows(page);
    arrive();
    await page.getByText("up to $128").first().waitFor();
    const after = await rows(page);
    check(
        before.join() === after.join(),
        `${what}: rows moved when the prices arrived: ${before} then ${after}`,
    );
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    check(wide <= width, `${what}: the page is ${wide}px wide`);
    const axe = await axeProblems(page, ".otb-section");
    check(axe.length === 0, `${what}: ${JSON.stringify(axe)}`);
    if (pictures)
        await page.screenshot({ path: join(pictures, `board-${width}-${colorScheme}.png`) });

    // The next visit: the last prices are there while the new ones are still on their way.
    held = new Promise(() => undefined);
    await page.reload();
    await page.getByText("up to $128").first().waitFor();
    console.log(`ok    the auction Board at ${what}`);
    await context.close();
}

await browser.close();
server.close();
clearTimeout(watchdog);
process.exit(0);
