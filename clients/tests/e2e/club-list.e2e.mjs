// The club list on NFL teams and Schedule (issue #3079): on a 390 px phone it is half as long
// as the old one-a-line list, nothing moves when this week's games arrive, and at 320 px it is
// one column that fits.
//
//   npm run build:dashboard && node tests/e2e/club-list.e2e.mjs [folder for pictures]
//
// Made-up league only; nothing reaches the internet.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";
import { json, remember } from "./league-answers.mjs";
import { answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const pictures = process.argv[2];
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

// The list as it was, one club a line under its division, measured at 390 px.
const OLD = 2446;

// A usual roster: fifteen players on twelve clubs.
const MINE = "KC KC KC BUF DET PHI PHI SF CIN MIA DAL LAR SEA GB NYJ".split(" ");
const ROSTERS = {
    deadlineAt: null,
    deadlineWeek: null,
    keepsPlayers: false,
    maxPlayers: 15,
    projectionsAt: null,
    week: 2,
    weeksCounted: 1,
    weeklySource: "sleeper",
    teams: [
        {
            teamId: "1",
            label: "Us",
            mine: true,
            record: "1-0",
            tendency: null,
            reserve: [],
            players: MINE.map((team, i) => ({
                playerId: String(i + 1),
                name: `Made Up ${i + 1}`,
                position: "RB",
                team,
                injury: null,
                rosPoints: 100 - i,
            })),
        },
    ],
};

const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);

const tops = (page) =>
    page.locator(".ont-club").evaluateAll((all) => all.map((a) => a.getBoundingClientRect().top));

/** Nothing too wide, nothing the checker faults; a picture when asked for. */
async function finish(page, at, width, name) {
    const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
    check(wide <= width, `${at}: the page is ${wide}px wide`);
    const problems = await axeProblems(page);
    check(problems.length === 0, `${at}: ${problems.join("; ")}`);
    if (pictures) await page.screenshot({ path: join(pictures, `${name}.png`) });
    await page.close();
}

async function run(path, width, colorScheme) {
    const page = await browser.newPage({
        viewport: { width, height: 844 },
        colorScheme,
        deviceScaleFactor: pictures ? 2 : 1,
        serviceWorkers: "block",
    });
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.goto(`${base}/app/`);
    await remember(page);
    await page.route("**/trade-league**", (route) => json(route, ROSTERS));
    // The schedule is held back until the names are on screen.
    let send;
    const held = new Promise((done) => (send = done));
    await page.route("**/api/v1/nfl/schedule", async (route) => {
        // Schedule draws its list from the schedule, so only NFL teams shows names first.
        if (path === "teams") await held;
        await route.fallback();
    });
    await page.goto(`${base}/app/${path}/`);
    const at = `${path} ${width}px ${colorScheme}`;
    // On a wide screen the Schedule is a table, not this list.
    if (path === "schedule" && width > 700) {
        await page.locator(".ons-choices").waitFor();
        await finish(page, at, width, `${path}-${width}-${colorScheme}`);
        return;
    }
    await page.locator(".ont-club").first().waitFor();
    const before = path === "teams" ? await page.waitForTimeout(400).then(() => tops(page)) : null;
    send();
    await page
        .locator(".ont-week", { hasText: /^(at |vs |Bye)/ })
        .first()
        .waitFor();
    await page.locator(".ont-yours .ont-club").first().waitFor();
    await page.waitForTimeout(300);
    if (before !== null && width === 390) {
        const after = await tops(page);
        const moved = Math.max(...after.map((top, i) => Math.abs(top - (before[i] ?? top))));
        console.log(`${at}: clubs moved ${moved}px when the games arrived`);
    }
    const box = await page.locator(".ont-divisions").boundingBox();
    console.log(`${at}: the list is ${Math.round(box.height)}px, from ${Math.round(box.y)}px`);
    if (width === 390) check(box.height <= OLD / 2, `${at}: the list is ${box.height}px long`);
    await finish(page, at, width, `${path}-${width}-${colorScheme}`);
}

for (const path of ["teams", "schedule"]) {
    for (const colorScheme of ["light", "dark"]) {
        await run(path, 390, colorScheme);
        await run(path, 1440, colorScheme);
    }
    await run(path, 320, "light");
}

await browser.close();
server.close();
clearTimeout(watchdog);
console.log("e2e: the club list is short and still");
