// Every page beside League, opened by someone whose league is on ESPN (issue #2264), on a
// phone and a laptop: each shows what it should of that league, with no error, nothing
// unfinished, no "Sleeper" where the league is ESPN's, no "Team 7" for a name, nothing wider
// than the screen, and asks the server nothing the check has no answer for. The pages are
// read from their page.json files, so a new one is walked without being added here. The League
// page is espn-league.e2e.mjs's.
//
//   npm run build && node tests/e2e/espn-pages.e2e.mjs
//
// The league is league-fixture.mjs's `espnLeague` (the real server's answers). What is not
// about the league (the board's players, dynasty values, past results) is screens.mjs's.
// OTC_SHOTS=<folder> also saves a screenshot of every page. Nothing reaches the internet,
// every wait has a limit, and the run is stopped after two minutes.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { readPages } from "../../scripts/pages.mjs";
import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { espnLeague, nflGames } from "./league-fixture.mjs";
import { ACCOUNT, BOARD, DYNASTY, answers, scoreboard } from "./screens.mjs";
import { EARLY_PICKS } from "./early-fixture.mjs";
import { SILHOUETTE } from "./trades-fixture.mjs";

const LAPTOP = { viewport: { width: 1366, height: 768 } };
const SHOTS = process.env.OTC_SHOTS ?? null;
const DIST = join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard");
const league = espnLeague();
const NAMED = /Sunday Made-Up League/;

/** Every page the build has (each folder's page.json, scripts/pages.mjs) is walked, so a new
 * one is checked without a line here: its heading drawn, and none of the faults below.
 *
 * PAGES adds to that, by folder. `shows`: words the page has only once it is drawn whole.
 * `then`: what else to do there. `general`: why it may say "Sleeper" or a "Team 3", which no
 * other page may to someone whose league is on ESPN. */
const PAGES = {
    "": { shows: /Your draft is done/ },
    account: { shows: /jake@example\.com/ },
    board: { shows: /Player 1\b/ },
    cheatsheet: {
        shows: NAMED,
        async then(page) {
            await page.getByRole("button", { name: "Make my sheet" }).click();
            await page.getByRole("article", { name: "Draft cheat sheet" }).waitFor();
        },
    },
    dynasty: { shows: /Player Number 0/ },
    keepers: { shows: /Sunday Made-Up League starts fresh every year/ },
    practice: { shows: NAMED },
    scouting: { shows: /We haven't read this league's past drafts yet/ },
    career: { general: "it shows Sleeper leagues and ESPN seasons" },
    "draft-order": { general: "the order is set on either site" },
    extension: { general: "it says Sleeper needs no extension" },
    grade: { general: "it grades Sleeper drafts only, and says so" },
    guide: { general: "it explains both sites" },
    guillotine: { general: "it was tried on Sleeper leagues" },
    handcuffs: { general: "it was tried on Sleeper leagues" },
    leaders: { shows: /Paper Lanterns/ },
    hindsight: { shows: NAMED, general: "Sleeper drafts are found here too" },
    monday: { shows: /Harbor Lights/ },
    moves: { general: "the clubs are from Sleeper's list of players" },
    new: { general: "it tells of both sites" },
    injuries: { general: "the injury tags are from Sleeper's list" },
    "next-season": { general: "the early drafts are Sleeper's" },
    privacy: { general: "it names both sites" },
    rankings: { general: "the projections are Sleeper's" },
    sample: { general: "it is a made-up Sleeper league" },
    rewind: { shows: NAMED, general: "Sleeper drafts are found here too" },
    "depth-watch": { general: "the depth charts are Sleeper's" },
    rookies: { general: "the depth charts are Sleeper's" },
    stats: { general: "the drafts replayed were Sleeper's" },
    streamers: { shows: /Paper Lanterns/, general: "the later weeks' projections are Sleeper's" },
    terms: { general: "it names both sites" },
    trending: { general: "the adds and drops are Sleeper's" },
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

/** The NFL-wide pages' answers, which the made-up server has no feeds for: made players. */
const made = (n, more) => ({
    playerId: String(100 + n),
    name: `Player Number ${n}`,
    position: ["QB", "RB", "WR"][n % 3],
    team: "KC",
    injury: null,
    ...more,
});
const ROOKIES = {
    season: 2027,
    lastSeason: false,
    teams: 12,
    ppr: 1,
    adpDays: 7,
    depthDate: "2027-08-19",
    players: [1, 2, 3].map((n) =>
        made(n, {
            playerId: `sleeper:${n}`,
            valueRank: n * 14,
            adp: n * 17,
            adpChange: 3,
            points: 190 - n * 9,
            depth: 2,
            draftRound: 1,
            draftPick: n * 6,
            undrafted: false,
        }),
    ),
    unnumbered: [],
};
const TRENDING = {
    hours: 24,
    week: 9,
    added: [1, 2, 3].map((n) => made(n, { count: 9000 - n, opponent: "@ BUF", fact: null })),
    dropped: [made(4, { count: 500, opponent: null, fact: null })],
};
const OUTLOOK = {
    season: 2027,
    week: 5,
    linesReadAt: "2027-10-03T12:00:00Z",
    games: [
        {
            away: "MIA",
            home: "BUF",
            kickoff: "2027-10-03T17:00:00Z",
            stadium: "A Made Up Stadium",
            city: "Buffalo",
            roof: "outdoors",
            sky: "ready",
            forecastFrom: null,
            rainMm: 0,
            tempF: 61,
            rain: false,
            counted: false,
            awayPoints: 20.5,
            homePoints: 23.5,
        },
    ],
};
const POOL = {
    season: 2026,
    status: "open",
    champion: null,
    clubs: ["KC", "DET"].map((team, i) => ({
        team,
        conference: i === 0 ? "AFC" : "NFC",
        seed: 1,
        out: false,
        gamesLeft: 2.4,
        divisional: 0.6,
        conferenceFinal: 0.4,
        superBowl: 0.18,
        champion: 0.09,
    })),
    players: [1, 2, 3].map((n) =>
        made(n, {
            perGame: 20 - n,
            games: 8,
            gamesLeft: 2.4,
            expected: 50 - n,
            final: 0.18,
            out: false,
        }),
    ),
};
const PLAYOFFS = JSON.parse(
    readFileSync(new URL("../fixtures/nfl-playoffs.json", import.meta.url), "utf8"),
);

const MONDAY = JSON.parse(
    readFileSync(new URL("../fixtures/monday-mock.json", import.meta.url), "utf8"),
);

/** The ages, rounds and splits pages' own numbers: made up, a few rows each. */
const AGES = {
    season: 2027,
    first: 1999,
    last: 2025,
    withoutBirthDate: 0,
    positions: ["QB", "RB", "WR", "TE"].map((position) => ({
        position,
        bars: [{ age: 25, top12: 20, top24: 40, again: 18, of: 39 }],
        oldest: [],
        youngest: [],
    })),
};
const DRAFT_ROUNDS = {
    teams: 12,
    years: [2015, 2025],
    rounds: [
        {
            round: 1,
            cells: ["QB", "RB", "WR", "TE"].map((position) => ({
                position,
                drafted: 50,
                top12: 20,
                top24: 30,
                top36: 40,
                best: [],
                worst: [],
            })),
        },
    ],
};
const SPLITS = { closed: "This season's games aren't in yet.", rows: [] };

/** What is not about the league, by path. */
const GENERAL = {
    "/api/v1/ages": AGES,
    "/api/v1/ages/yours": { players: [] },
    "/api/v1/draft-rounds": DRAFT_ROUNDS,
    "/api/v1/practice/monday": MONDAY,
    "/api/v1/milestones": {
        season: 2026,
        week: 1,
        live: false,
        birthdays: [],
        former: [],
        marks: [
            {
                player: made(1),
                kind: "season",
                stat: "rush_yd",
                mark: 1000,
                have: 950,
                missing: 50,
                average: 70,
                gamesLeft: 1,
            },
        ],
    },
    "/api/v1/nfl/splits": SPLITS,
    "/api/v1/account": ACCOUNT,
    "/api/v1/account/draft-reading": {},
    "/api/v1/alerts": { available: false },
    "/api/v1/board": BOARD,
    "/api/v1/board/notes": [],
    "/api/v1/board/since": { since: "2027-07-04", off: false, hasList: false, players: [] },
    "/api/v1/depth-changes": { since: "2027-07-01", changes: [] },
    "/api/v1/dynasty/trade-values": DYNASTY,
    "/api/v1/rewind": ["2025"],
    "/api/v1/nfl/outlook": OUTLOOK,
    "/api/v1/early-picks": EARLY_PICKS,
    [`/api/v1/espn/leagues/${league.leagueId}/advice-record`]: {
        season: 2026,
        missing: [],
        total: {
            advised: 0,
            right: 0,
            wrong: 0,
            level: 0,
            unknown: 0,
            made: 0,
            points: 0,
            outReplaced: 0,
            outPoints: 0,
        },
        weeks: [],
    },
    [`/api/v1/espn/leagues/${league.leagueId}/pickup-record`]: {
        season: 2026,
        scored: true,
        pickups: [],
        total: { advised: 0, made: 0, madePoints: 0, scored: 0, allPoints: 0, lost: 0 },
    },
    "/api/v1/preseason": {
        season: 2026,
        current: false,
        lines: [
            {
                week: 1,
                day: "2026-08-13",
                gameId: "made-up-game",
                playerId: "made-up-1",
                name: "A Made Up Back",
                position: "RB",
                team: "KC",
                started: true,
                snaps: 18,
                teamSnaps: 64,
                targets: 2,
                carries: 9,
                catches: 1,
                rushYards: 30,
                receivingYards: 8,
                passes: 0,
                completions: 0,
                passYards: 0,
                touchdowns: 0,
            },
        ],
        satOut: [],
    },
    "/api/v1/injuries": {
        season: 2026,
        week: 17,
        published: "2027-01-01T07:01:00Z",
        games: [
            {
                away: "DEN",
                home: "KC",
                kickoff: "2027-01-03T18:00:00Z",
                days: ["2026-12-30", "2026-12-31", "2027-01-01"],
                players: [
                    {
                        playerId: "made-up-1",
                        name: "Made Up Player",
                        team: "KC",
                        position: "RB",
                        injury: "Hamstring",
                        practice: ["limited", "limited", "later"],
                        status: "Questionable",
                        tag: "Out",
                        tagAt: "2027-01-02T20:00:00Z",
                    },
                ],
            },
        ],
    },
    "/api/v1/draft-class": {
        year: 2026,
        years: [2026],
        players: [
            {
                name: "Made Up",
                position: "WR",
                college: "Nowhere State",
                height: 73,
                weight: 200,
                round: 1,
                pick: 10,
                club: "DET",
                tests: [],
                alike: [],
            },
        ],
    },
    // The games of the week the league is in: "Your Sunday" counts no other week's lineup.
    "/api/v1/nfl/games": {
        ...nflGames(),
        week: league.answer(`/api/v1/espn/leagues/${league.leagueId}/lineup`).week,
    },
    "/api/v1/nfl/playoffs": PLAYOFFS,
    "/api/v1/nfl/playoffs/mine": { failed: false, players: [] },
    "/api/v1/playoff-pool": POOL,
    "/api/v1/rookies": ROOKIES,
    "/api/v1/sheet": SHEET,
    "/api/v1/stats": JSON.parse(scoreboard),
    "/api/v1/trending": TRENDING,
    "/api/v1/trending/leagues": {
        leagues: [
            { platform: "espn", leagueId: league.leagueId, known: true, free: ["101"], ids: {} },
        ],
    },
};

/** The server's answers for the pages, by path: whatever a page asks after the "?". */
const beside = Object.fromEntries(
    Object.entries(league.beside).map(([path, said]) => [path.split("?")[0], said]),
);

function answer(url) {
    if (Object.hasOwn(GENERAL, url.pathname)) return { status: 200, body: GENERAL[url.pathname] };
    if (Object.hasOwn(beside, url.pathname)) return beside[url.pathname];
    const body = league.answer(url.pathname + url.search);
    return body === null ? null : { status: 200, body };
}

const json = (route, status, body) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function open(browser, settings) {
    const context = await browser.newContext(settings);
    const unanswered = [];
    // What nothing below answers.
    await context.route("**/api/v1/**", (route) => {
        const url = new URL(route.request().url());
        unanswered.push(url.pathname + url.search);
        return json(route, 503, { detail: "Not in this test." });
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
    // What is about no league is the other checks' (screens.mjs); what this league's own
    // server says goes on top of it.
    await answers(page);
    await page.route("**/api/v1/**", (route) => {
        const said = answer(new URL(route.request().url()));
        return said === null ? route.fallback() : json(route, said.status, said.body);
    });
    await page.route(/sleepercdn\.com|espncdn\.com/, (route) =>
        route.fulfill({ status: 200, contentType: "image/svg+xml", body: SILHOUETTE }),
    );
    await page.clock.install({ time: new Date(league.now) });
    return { context, page, unanswered };
}

async function faultsOf(page, width, strict) {
    const found = await page.evaluate(() => ({
        said: document.body.innerText,
        wide: document.documentElement.scrollWidth,
    }));
    const faults = [];
    const near = (at) => found.said.slice(Math.max(0, at - 40), at + 60).replaceAll("\n", " ");
    // The guide's own words name a "Team 3"; on a page of the league it would be a team.
    const odd = (strict ? NAMELESS : UNFINISHED).exec(found.said);
    if (odd !== null) faults.push(`it says "${near(odd.index)}"`);
    if (strict) {
        const rest = ALLOWED.reduce((text, sentence) => text.replace(sentence, ""), found.said);
        const at = rest.search(/Sleeper/);
        if (at >= 0)
            faults.push(
                `it speaks of Sleeper: "${rest.slice(Math.max(0, at - 40), at + 60)}" (if that is right to say, give the page a "general" reason in PAGES)`,
            );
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
        for (const name of known) {
            if (name in ELSEWHERE) continue;
            const { shows, general, then } = PAGES[name] ?? {};
            const label = `/${name}`;
            try {
                await page.goto(`${base}/${name === "" ? "" : `${name}/`}`);
                const drawn = shows === undefined ? page.locator("h1") : page.getByText(shows);
                await drawn.filter({ visible: true }).first().waitFor();
                await then?.(page);
                await page.waitForLoadState("networkidle");
                const faults = await faultsOf(page, width, general === undefined);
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

const known = new Set(readPages().map((p) => p.folder));
const gone = [...Object.keys(PAGES), ...Object.keys(ELSEWHERE)].filter((name) => !known.has(name));
check(gone.length === 0, `every page named here still exists (gone: ${gone.join(", ") || "none"})`);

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
