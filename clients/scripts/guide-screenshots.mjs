// Takes the user guide's pictures (src/dashboard/guide/img/) from the demo, the
// dashboard and the extension's settings page, on made-up data. Run it after a change
// that alters how they look (npm run pictures retakes the store's and the front page's too):
//
//     npm run build && npm run guide:screenshots
//
// Needs the built demo, dashboard and extension, and Chromium (as for npm run test:e2e;
// OTC_CHROMIUM names a browser binary). Never run in CI: the pictures are checked in.
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "../tests/e2e/server.mjs";
import { saveWebp } from "./webp.mjs";
import {
    GUIDE_NOW,
    guideLineup,
    guidePlayers,
    guideRules,
    guideWaivers,
    guideWeeksAhead,
} from "./guide-league.mjs";
import { hideResearch } from "./no-research.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "src", "dashboard", "guide", "img");
const executablePath = process.env.OTC_CHROMIUM;
const launch = executablePath ? { executablePath } : {};
const WAIT = 20_000;
/** Every picture is taken in the dark colors, so they match each other on either page. */
const LOOK = { deviceScaleFactor: 2, colorScheme: "dark", timezoneId: "America/Chicago" };

/** Pictures of the panel in the demo: [file, demo state, tab]. */
const PANEL_SHOTS = [
    ["panel-choose-team.webp", "picker", "advice"],
    ["panel-advice.webp", "mine", "advice"],
    ["panel-who-lasts.webp", "mine", "odds"],
    ["panel-opponents.webp", "mine", "opponents"],
];

/** Pictures of the League page: [file, button]. */
const LEAGUE_SHOTS = [
    ["league-this-week.webp", "This week"],
    ["league-lineup.webp", "Lineup"],
    ["league-waivers.webp", "Waivers"],
];
/** Pictures of League pages opened by their address: [file, address after the #]. */
const PAGE_SHOTS = [
    ["league-weeks-ahead.webp", "weeks-ahead"],
    ["league-players.webp", "players"],
    ["league-rules.webp", "league-rules"],
];
/** How much of a phone page a picture shows, in pixels. */
const PHONE_PART = 640;

async function listen(server) {
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    return `http://127.0.0.1:${server.address().port}`;
}

async function panelShots(browser) {
    const { server } = standInServer([], { staticDir: join(root, "dist", "demo") });
    const base = await listen(server);
    try {
        const page = await browser.newPage({
            viewport: { width: 1280, height: 860 },
            ...LOOK,
        });
        for (const [file, state, tab] of PANEL_SHOTS) {
            await page.goto(`${base}/index.html?state=${state}&tab=${tab}&frozen=1`);
            await page.locator("#overlay [data-testid=otc-panel]").waitFor({ timeout: WAIT });
            await hideResearch(page);
            await page.waitForTimeout(300);
            const box = await page.locator("#overlay").boundingBox();
            const clip = { x: box.x, y: box.y, width: box.width, height: PHONE_PART };
            await saveWebp(browser, await page.screenshot({ clip }), join(out, file));
            console.log(`wrote ${file}`);
        }
        await page.close();
    } finally {
        server.close();
    }
}

/** Made-up players for the tier list, best first. */
const BOARD_PLAYERS = [
    ["Rivera Stone", "RB", "ATL"],
    ["Marcus Dell", "WR", "CIN"],
    ["Tyrell Hobbs", "WR", "MIN"],
    ["Devon Pryce", "RB", "DET"],
    ["Aiden Cross", "QB", "BUF"],
    ["Colt Reyes", "WR", "DAL"],
    ["Quincy Adeyemi", "TE", "ARI"],
    ["Nate Okafor", "RB", "PHI"],
    ["Eli Marsh", "WR", "LAR"],
    ["Silas Boone", "QB", "BAL"],
];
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
    replacement: {},
    players: BOARD_PLAYERS.map(([name, position, team], i) => ({
        playerId: `sleeper:x${i}`,
        name,
        position,
        team,
        points: 331 - i * 6,
        value: 158 - i * 4 - Math.floor(i / 3) * 9,
        valueRank: i + 1,
        overallTier: Math.floor(i / 3) + 1,
        positionTier: 1,
        adp: i + 1.4,
        adpGap: 0,
        label: null,
        adpChange: null,
        injury: null,
    })),
};
const LEAGUE = "1190000000000000001";
const SAVED = {
    "ontheclock.dashboard.v1": { token: "k".repeat(24), draftId: null, slots: {} },
    "ontheclock.league.v1": { leagueId: LEAGUE, username: "you", name: "Lakeside League" },
    "ontheclock.setup.v1": {
        source: { kind: "sleeper", id: LEAGUE, name: "Lakeside League" },
        platform: "sleeper",
        teams: 12,
        scoring: "ppr",
        scoringChecked: true,
        settingsRead: true,
        formatRead: true,
        slot: 3,
    },
};

/** Two hours before the made-up league's draft. */
const DRAFT_NIGHT = Date.UTC(2027, 7, 28, 23, 0);

/** The Draft page on a phone, with that league's draft to open. */
async function phoneShot(browser) {
    const { server } = standInServer([], { staticDir: join(root, "dist", "dashboard") });
    const base = await listen(server);
    try {
        const page = await browser.newPage({
            viewport: { width: 390, height: 844 },
            ...LOOK,
        });
        await page.clock.setFixedTime(new Date(DRAFT_NIGHT - 2 * 3600 * 1000));
        await page.addInitScript((saved) => {
            for (const [key, value] of Object.entries(saved))
                globalThis.localStorage.setItem(key, JSON.stringify(value));
        }, SAVED);
        const league = {
            leagueId: LEAGUE,
            name: "Lakeside League",
            teams: 12,
            guillotine: false,
            status: "pre_draft",
            draftId: "900001",
            draftStart: DRAFT_NIGHT,
            draftSlot: 3,
            season: "2027",
            previousLeagueId: null,
        };
        await page.route("**/api/v1/**", (route) => {
            const url = route.request().url();
            if (url.includes("/sleeper/users/")) return route.fulfill({ json: [league] });
            if (url.includes("/sleeper/leagues/")) return route.fulfill({ json: league });
            if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
            return route.fulfill({ status: 404, json: {} });
        });
        await page.goto(`${base}/`);
        await page.getByRole("button", { name: "Open the draft" }).waitFor({ timeout: WAIT });
        await page.waitForTimeout(600);
        const clip = { x: 0, y: 0, width: 390, height: PHONE_PART };
        await saveWebp(browser, await page.screenshot({ clip }), join(out, "phone-setup.webp"));
        console.log("wrote phone-setup.webp");
        await page.close();
    } finally {
        server.close();
    }
}

/** What the pages' own server would answer for the made-up league. */
function answer(url) {
    if (url.includes("/board/notes")) return [];
    if (url.includes("/board?")) return BOARD;
    if (url.includes("/lineup")) return guideLineup();
    if (url.includes("/weeks-ahead")) return guideWeeksAhead();
    if (url.includes("/rules")) return guideRules();
    if (url.includes("/players?")) return guidePlayers();
    if (/\/waivers|\/leagues\/\d+\?/.test(url)) return guideWaivers();
    return null;
}

/** A page on a phone, from the element that starts the part worth showing. The screen ends
 * where the picture ends, so the menu and the button that stay at its foot are whole. */
async function shotFrom(page, file, selector, height) {
    const box = await page.locator(selector).first().boundingBox();
    if (box === null) throw new Error(`${file}: nothing on the page matches ${selector}`);
    const y = Math.max(0, Math.round(box.y) - 12);
    await page.setViewportSize({ width: 390, height: y + height });
    await page.waitForTimeout(300);
    const clip = { x: 0, y, width: 390, height };
    await saveWebp(page.context().browser(), await page.screenshot({ clip }), join(out, file));
    console.log(`wrote ${file}`);
}

/** The League page's main buttons and the tier list, for a made-up league and players. */
async function pageShots(browser) {
    const { server } = standInServer([], { staticDir: join(root, "dist", "dashboard") });
    const base = await listen(server);
    try {
        const context = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
            serviceWorkers: "block",
            ...LOOK,
        });
        await context.addInitScript((saved) => {
            for (const [key, value] of Object.entries(saved))
                globalThis.localStorage.setItem(key, JSON.stringify(value));
        }, SAVED);
        const page = await context.newPage();
        // The made-up league's own Tuesday, so nothing on the page reads as days old.
        await page.clock.setFixedTime(new Date(GUIDE_NOW));
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/api/v1/**", (route) => {
            const body = answer(route.request().url());
            return body === null
                ? route.fulfill({ status: 404, json: {} })
                : route.fulfill({ json: body });
        });
        await page.goto(`${base}/league/index.html`);
        for (const [file, tab] of LEAGUE_SHOTS) {
            const bar = page.getByRole("group", { name: "Section" });
            await bar.getByRole("button", { name: tab, exact: true }).click();
            await page.waitForTimeout(1200);
            await shotFrom(page, file, '[aria-label="Section"]', PHONE_PART);
        }
        for (const [file, address] of PAGE_SHOTS) {
            await page.setViewportSize({ width: 390, height: 844 });
            await page.goto(`${base}/league/index.html#${address}`);
            await page.getByRole("heading", { level: 2 }).first().waitFor({ timeout: WAIT });
            await page.waitForTimeout(1200);
            await shotFrom(page, file, '[aria-label="Section"]', PHONE_PART);
        }
        await page.goto(`${base}/board/index.html`);
        await page.locator(".otb-tier").first().waitFor({ timeout: WAIT });
        await page.waitForTimeout(600);
        await shotFrom(page, "prep-tiers.webp", ".ots-league", PHONE_PART);
        await context.close();
    } finally {
        server.close();
    }
}

async function settingsShot() {
    const extension = join(root, "dist", "extension");
    const profile = mkdtempSync(join(tmpdir(), "ontheclock-shots-"));
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...launch,
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 420, height: 640 },
        ...LOOK,
    });
    try {
        const isSettings = (p) => p.url().includes("/options.html");
        for (let i = 0; !context.pages().some(isSettings) && i < 400; i += 1)
            await new Promise((resolve) => setTimeout(resolve, 50));
        const page = context.pages().find(isSettings);
        if (page === undefined) throw new Error("the settings page did not open on install");
        await page.getByText("Welcome to Handcuff").waitFor({ timeout: WAIT });
        await saveWebp(context, await page.screenshot(), join(out, "settings-welcome.webp"));
        console.log("wrote settings-welcome.webp");
    } finally {
        await context.close();
        rmSync(profile, { recursive: true, force: true });
    }
}

const browser = await chromium.launch(launch);
try {
    await panelShots(browser);
    await phoneShot(browser);
    await pageShots(browser);
} finally {
    await browser.close();
}
await settingsShot();
