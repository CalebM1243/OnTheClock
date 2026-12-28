// Every page beside League, opened by someone whose league is on ESPN (issue #2264), on a
// phone and a laptop: each shows what it should of that league, with no error, nothing
// unfinished, no "Sleeper" where the league is ESPN's, no "Team 7" for a name, nothing wider
// than the screen, and asks the server nothing the check has no answer for. A page that is
// built but not in PAGES fails the check. The League page is espn-league.e2e.mjs's.
//
//   npm run build && node tests/e2e/espn-pages.e2e.mjs
//
// The league is league-fixture.mjs's `espnLeague` (the real server's answers). What is not
// about the league (the board's players, dynasty values, past results) is screens.mjs's.
// OTC_SHOTS=<folder> also saves a screenshot of every page. Nothing reaches the internet,
// every wait has a limit, and the run is stopped after two minutes.
import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { espnLeague } from "./league-fixture.mjs";
import { ACCOUNT, BOARD, DYNASTY, scoreboard } from "./screens.mjs";
import { SILHOUETTE } from "./trades-fixture.mjs";

const LAPTOP = { viewport: { width: 1366, height: 768 } };
const SHOTS = process.env.OTC_SHOTS ?? null;
const DIST = join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard");
const league = espnLeague();
const NAMED = /Sunday Made-Up League/;

/** Built page (its folder) -> words it shows once drawn. `ofLeague`: it is about the chosen
 * league, so it must not speak of Sleeper beyond ALLOWED. `then`: what else to do there. */
const PAGES = {
    "": { shows: /Your draft is done/, ofLeague: true },
    board: { shows: /Player 1\b/, ofLeague: true },
    cheatsheet: {
        shows: NAMED,
        ofLeague: true,
        async then(page) {
            await page.getByRole("button", { name: "Make my sheet" }).click();
            await page.getByRole("article", { name: "Draft cheat sheet" }).waitFor();
        },
    },
    keepers: { shows: /Sunday Made-Up League starts fresh every year/, ofLeague: true },
    practice: { shows: NAMED, ofLeague: true },
    scouting: { shows: /We haven't read this league's past drafts yet/, ofLeague: true },
    account: { shows: /jake@example\.com/ },
    dynasty: { shows: /Player Number 0/ },
    extension: { shows: /Get the Chrome extension/ },
    guide: { shows: /Start here/ },
    guillotine: { shows: /survive/ },
    handcuffs: { shows: /Should you handcuff/ },
    new: { shows: /What's new/ },
    privacy: { shows: /Privacy policy/ },
    problem: { shows: /Report a problem/ },
    rewind: { shows: /Replay one of your drafts/ },
    stats: { shows: /What the advice would have done/ },
    strategies: { shows: /Which draft strategies work/ },
    terms: { shows: /Terms of use/ },
};

/** Pages built but not walked here, and why. */
const ELSEWHERE = {
    league: "espn-league.e2e.mjs walks it",
    try: "a made-up draft for a visitor: it has no league",
};

/** The only places a page about an ESPN league may say "Sleeper". */
const ALLOWED = [/Follow a Sleeper draft instead/g];

/** What no page may show: an unfinished word, or a team's number where its name belongs. */
const UNFINISHED = /\bundefined\b|\bNaN\b|\bnull\b|\[object|-160\d\d/;
const NAMELESS = new RegExp(`${UNFINISHED.source}|\\bTeam \\d+\\b`);

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** A made-up sheet for twelve teams: only what the page needs to draw one. */
const SHEET = {
    snapshot: {
        version: 1,
        picksMade: 0,
        context: {
            season: "2027",
            settings: { teams: 12, rounds: 16, draftType: "snake", reversalRound: 0 },
            slotToManagerId: { 1: "m1" },
            tradedPicks: [],
            managers: [{ platformId: "m1", teamName: "Alpha", displayName: "a" }],
            roster: { slots: { QB: 1, RB: 2, WR: 2, TE: 1 }, positionLimits: {} },
        },
    },
    advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
    availability: null,
    noOddsBecause: null,
    board: [],
};

/** What is not about the league, by path. */
const GENERAL = {
    "/api/v1/account": ACCOUNT,
    "/api/v1/account/draft-reading": {},
    "/api/v1/alerts": { available: false },
    "/api/v1/board": BOARD,
    "/api/v1/board/notes": [],
    "/api/v1/dynasty/trade-values": DYNASTY,
    "/api/v1/rewind": ["2025"],
    "/api/v1/sheet": SHEET,
    "/api/v1/stats": JSON.parse(scoreboard),
};

function answer(url) {
    if (Object.hasOwn(GENERAL, url.pathname)) return { status: 200, body: GENERAL[url.pathname] };
    if (Object.hasOwn(league.beside, url.pathname)) return league.beside[url.pathname];
    const body = league.answer(url.pathname + url.search);
    return body === null ? null : { status: 200, body };
}

async function open(browser, settings) {
    const context = await browser.newContext(settings);
    const unanswered = [];
    await context.route(/sleepercdn\.com|espncdn\.com/, (route) =>
        route.fulfill({ status: 200, contentType: "image/svg+xml", body: SILHOUETTE }),
    );
    await context.route("**/api/v1/**", (route) => {
        const url = new URL(route.request().url());
        const said = answer(url);
        if (said === null) unanswered.push(url.pathname + url.search);
        return route.fulfill({
            status: said?.status ?? 503,
            contentType: "application/json",
            body: JSON.stringify(said?.body ?? { detail: "Not in this test." }),
        });
    });
    await context.addInitScript((leagueId) => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        store.setItem("ontheclock.league.platform.v1", "espn");
        store.setItem("ontheclock.league.espn.v1", leagueId);
    }, league.leagueId);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.clock.install({ time: new Date(league.now) });
    return { context, page, unanswered };
}

async function faultsOf(page, width, ofLeague) {
    const found = await page.evaluate(() => ({
        said: document.body.innerText,
        wide: document.documentElement.scrollWidth,
    }));
    const faults = [];
    const near = (at) => found.said.slice(Math.max(0, at - 40), at + 60).replaceAll("\n", " ");
    // The guide's own words name a "Team 3"; on a page of the league it would be a team.
    const odd = (ofLeague ? NAMELESS : UNFINISHED).exec(found.said);
    if (odd !== null) faults.push(`it says "${near(odd.index)}"`);
    if (ofLeague) {
        const rest = ALLOWED.reduce((text, sentence) => text.replace(sentence, ""), found.said);
        const at = rest.search(/Sleeper/);
        if (at >= 0)
            faults.push(`it speaks of Sleeper: "${rest.slice(Math.max(0, at - 40), at + 60)}"`);
    }
    if ((await page.getByRole("button", { name: /^Try again/ }).count()) > 0)
        faults.push("it has a Try again row");
    if ((await page.getByRole("alert").filter({ hasText: /\S/ }).count()) > 0)
        faults.push(`an alert: ${await page.getByRole("alert").first().innerText()}`);
    if (found.wide > width + 1) faults.push(`${found.wide} px wide on a ${width} px screen`);
    return faults;
}

async function walk(browser, base, device, settings) {
    const { context, page, unanswered } = await open(browser, settings);
    const problems = [];
    const { width } = settings.viewport;
    try {
        // As a person does: the League page first, which notes the league for the others.
        await page.goto(`${base}/league/`);
        await page
            .getByText(/Alden|Your Team/)
            .first()
            .waitFor();
        await page.waitForLoadState("networkidle");
        for (const [name, { shows, ofLeague = false, then }] of Object.entries(PAGES)) {
            const label = `/${name}`;
            try {
                await page.goto(`${base}/${name === "" ? "" : `${name}/`}`);
                await page.getByText(shows).filter({ visible: true }).first().waitFor();
                await then?.(page);
                await page.waitForLoadState("networkidle");
                const faults = await faultsOf(page, width, ofLeague);
                problems.push(...faults.map((fault) => `${label}: ${fault}`));
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `espn-page-${device}-${name || "draft"}.png`),
                        fullPage: true,
                    });
            } catch (error) {
                const said = (await page.locator("body").innerText()).replaceAll("\n", " ");
                problems.push(
                    `${label}: ${error.message.split("\n")[0]} on: ${said.slice(0, 500)}`,
                );
            }
        }
    } finally {
        await context.close();
    }
    problems.push(...unanswered.map((path) => `no answer for ${path}`));
    return problems.map((line) => `${device}: ${line}`);
}

const built = readdirSync(DIST, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(DIST, entry.name, "index.html")))
    .map((entry) => entry.name);
const unlisted = built.filter((name) => !(name in PAGES) && !(name in ELSEWHERE));
check(
    unlisted.length === 0,
    `every built page is walked with an ESPN league${unlisted.length ? `; add to PAGES in espn-pages.e2e.mjs: ${unlisted.join(", ")}` : ""}`,
);

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(DIST);
const base = `http://127.0.0.1:${server.address().port}`;
try {
    const problems = (
        await Promise.all([
            walk(browser, base, "phone", PHONE),
            walk(browser, base, "laptop", LAPTOP),
        ])
    ).flat();
    check(
        problems.length === 0,
        `every page beside League opens whole with an ESPN league${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
    );
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
