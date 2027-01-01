// A reload keeps what was chosen and the place on the page (issue #2984): the Board's position
// and filter, the Rankings' position, span and scoring, and All players' position, on a phone. A new tab starts fresh.
//
//   npm run build:dashboard && node tests/e2e/choices-reload.e2e.mjs [folder for pictures]
//
/* global window, scrollY -- the functions given to the browser. */
// Made-up players; nothing reaches the internet. The whole run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";
import { remember } from "./league-answers.mjs";
import { NEW_SCREENS } from "./new-screens.mjs";
import { answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const pictures = process.argv[2];
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const PLAYERS = Array.from({ length: 80 }, (_, i) => ({
    playerId: `sleeper:${i + 1}`,
    name: `Made Up${i + 1}`,
    position: i % 2 ? "RB" : "WR",
    team: i % 3 ? "KC" : "BUF",
    points: 320 - i * 2,
    value: 160 - i * 2,
    valueRank: i + 1,
    overallTier: 1 + Math.floor(i / 8),
    positionTier: 1 + Math.floor(i / 8),
    adp: i + 1,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    ...(i % 2 ? { rookie: true } : {}),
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
const RANKINGS = {
    closed: null,
    projectionsAt: null,
    week: 3,
    weeks: 15,
    players: Array.from({ length: 80 }, (_, i) => ({
        playerId: String(i + 1),
        name: `Made Up${i + 1}`,
        position: "WR",
        team: "KC",
        opponent: "BUF",
        home: true,
        kickoff: null,
        injury: null,
        move: null,
        points: 30 - i * 0.3,
        rank: i + 1,
        scored: null,
        state: "upcoming",
    })),
};

const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);
const json = (body) => (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });

async function phone(colorScheme) {
    const context = await browser.newContext({
        viewport: { width: 390, height: 780 },
        hasTouch: true,
        isMobile: true,
        colorScheme,
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.route("**/api/v1/board?**", json(BOARD));
    await page.route("**/api/v1/rankings?**", json(RANKINGS));
    return page;
}

const pressed = (page, name) =>
    page.getByRole("button", { name, exact: true }).first().getAttribute("aria-pressed");

/** Scrolls down, reloads, and says whether the page came back to the same place. */
async function reloadAt(page, what) {
    await page.evaluate(() => window.scrollTo(0, 900));
    await page.waitForFunction(() => scrollY > 800);
    // The page hears of a scroll with its next frame (site/place.ts). A reload sent before that,
    // which no hand is quick enough for, comes back to where the page stood until then.
    await page.evaluate(
        () =>
            new Promise((done) =>
                window.requestAnimationFrame(() => window.requestAnimationFrame(done)),
            ),
    );
    const before = await page.evaluate(() => scrollY);
    await page.reload();
    await page.waitForFunction((y) => Math.abs(scrollY - y) < 2, before);
    console.log(`ok    ${what}: the same place after a reload`);
}

for (const colorScheme of ["light", "dark"]) {
    const page = await phone(colorScheme);
    await page.goto(`${base}/app/board/`);
    await page.getByRole("button", { name: "RB", exact: true }).first().click();
    await page.getByRole("button", { name: "Filter", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "Filter players" });
    await sheet.getByLabel("Rookies only").check();
    await page.goBack();
    await sheet.waitFor({ state: "detached" });
    await reloadAt(page, `Board ${colorScheme}`);
    check((await pressed(page, "RB")) === "true", "Board: the position is gone after a reload");
    await page.getByRole("button", { name: "Filter, 1" }).waitFor();
    if (pictures) await page.screenshot({ path: join(pictures, `board-390-${colorScheme}.png`) });

    await page.goto(`${base}/app/rankings/`);
    await page.getByRole("button", { name: "WR", exact: true }).click();
    await page.getByRole("button", { name: "Rest of season" }).click();
    await page.getByLabel("Scoring").selectOption({ label: "Standard" });
    await page.getByRole("button", { name: /Show more/ }).click();
    await page.getByText("Made Up80").first().waitFor();
    const address = new URL(page.url()).search;
    check(
        address === "?position=WR&span=rest&scoring=std",
        `Rankings: the address says ${address}`,
    );
    await reloadAt(page, `Rankings ${colorScheme}`);
    for (const name of ["WR", "Rest of season"]) {
        check((await pressed(page, name)) === "true", `Rankings: ${name} is gone after a reload`);
    }
    const scoring = await page.getByLabel("Scoring").inputValue();
    check(scoring === "std", `Rankings: the scoring is ${scoring} after a reload`);
    const axe = await axeProblems(page, ".otrk-pickers");
    check(axe.length === 0, `${colorScheme}: ${JSON.stringify(axe)}`);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    check(wide <= 390, `${colorScheme}: the page is ${wide}px wide on a 390px phone`);
    if (pictures)
        await page.screenshot({ path: join(pictures, `rankings-390-${colorScheme}.png`) });

    const all = NEW_SCREENS.find((screen) => screen.name === "All players");
    await all.before(page);
    await page.goto(`${base}/app${all.path}`);
    await remember(page);
    await all.act(page);
    const positions = page.getByRole("group", { name: "Position" });
    await positions.getByRole("button", { name: "WR", exact: true }).click();
    await page.getByRole("button", { name: "Free only" }).click();
    await page.locator(".otl-all tbody tr").first().waitFor();
    await reloadAt(page, `All players ${colorScheme}`);
    for (const name of ["WR", "Free only"]) {
        check(
            (await pressed(page, name)) === "true",
            `All players: ${name} is gone after a reload`,
        );
    }
    if (pictures)
        await page.screenshot({ path: join(pictures, `all-players-390-${colorScheme}.png`) });

    // A new tab is a new visit: the Board starts where it always has.
    const fresh = await page.context().newPage();
    fresh.setDefaultTimeout(WAIT);
    await answers(fresh);
    await fresh.route("**/api/v1/board?**", json(BOARD));
    await fresh.goto(`${base}/app/board/`);
    await fresh.getByRole("button", { name: "Filter", exact: true }).waitFor();
    check((await pressed(fresh, "RB")) === "false", "a new tab starts on the kept position");
    console.log(`ok    a new tab starts fresh, ${colorScheme}`);
    await page.context().close();
}

await browser.close();
server.close();
clearTimeout(watchdog);
