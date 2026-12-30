// Accessibility of the panel and the phone page, in a real Chromium: every state of
// the demo panel on every tab, on a desktop and on a phone, and the dashboard's own
// pages, checked against WCAG 2.2 A and AA (and axe's best practices) with axe-core.
// Then each control's size: at least 24 by 24 px (WCAG 2.2's minimum), 40 px high on
// a touch screen where the panel promises finger-sized targets.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/a11y.e2e.mjs
//
// Nothing reaches the internet: both builds are served from 127.0.0.1. Every wait has
// a limit, and the whole run is stopped after five minutes.
import { checkedPages } from "../../scripts/pages.mjs";
import { SEASONS } from "./screens.mjs";
import { existsSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { extname, join, posix } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { CALM, AXE_RULES, still, unpin } from "./audit.mjs";
import { lanes } from "./audit.mjs";
import { EARLY_PICKS } from "./early-fixture.mjs";
import {
    bothLineups,
    followedPlayers,
    justNow,
    leagueActivity,
    lineupAdvice,
    nflBox,
    nflGames,
    otherGames,
    weekPreview,
} from "./league-fixture.mjs";
import { answerAll } from "./league-answers.mjs";
import { pastYearAnswers, pastYearDraft, pastYearEnd, pastYearWeek } from "./past-year-answers.mjs";
import { PUZZLE, answers, noPictures } from "./screens.mjs";
import { SILHOUETTE, TRADES_CARD } from "./trades-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const axeSource = readFileSync(
    createRequire(import.meta.url).resolve("axe-core/axe.min.js"),
    "utf8",
);
const WAIT = 15_000;
const STATES = [
    "mine",
    "waiting",
    "picker",
    "connecting",
    "offline",
    "noadvice",
    "stale",
    "lost",
    "tossup",
    "gone",
    "firstlook",
    "took",
    "openspot",
    "checking",
    "nominate",
    "nominating",
    "auction",
    "auctionbuy",
    "noorder",
    "dynasty",
    "rookie",
    "report",
];
const TABS = ["advice", "odds", "opponents"];
/** The player finder, filled in: a name, a position, a name nobody has, and the list's tabs. */
const FINDS = [
    ["mine", "advice", "find=metcalf"],
    ["mine", "advice", "pos=RB"],
    ["mine", "advice", "find=zzzz"],
    ["mine", "odds", "find=metcalf"],
    ["auction", "advice", "pos=RB"],
];
/** The tabs a state shows: the draft report only once the draft is over. */
const tabsOf = (state) => (state === "report" ? [...TABS, "report"] : TABS);
const TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
};

const watchdog = setTimeout(() => {
    console.error("e2e: still running after ten minutes, giving up");
    process.exit(2);
}, 600_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

/** A folder served as it is, with index.html for any path that is no file. */
function serve(folder) {
    const server = createServer((request, response) => {
        const path = posix.normalize(decodeURIComponent(new URL(request.url, "http://x").pathname));
        let file = join(folder, path);
        if (!file.startsWith(folder) || !existsSync(file) || !statSync(file).isFile())
            file = join(folder, path.endsWith("/") ? path : "", "index.html");
        if (!existsSync(file)) file = join(folder, "index.html");
        response.setHeader("content-type", TYPES[extname(file)] ?? "application/octet-stream");
        response.end(readFileSync(file));
    });
    return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

/** The account page's API answers, by state. */
const ACCOUNT = {
    name: "jake",
    signIn: "google",
    email: "jake@example.com",
    createdAt: "2026-12-01T10:00:00Z",
    lastSeenAt: "2026-12-14T22:00:00Z",
    sessions: [
        {
            id: 7,
            current: true,
            lastUsedAt: "2026-12-14T22:00:00Z",
            kind: "web",
            createdAt: "2026-12-14T22:00:00Z",
            expiresAt: "2027-01-13T22:00:00Z",
        },
        {
            id: 9,
            current: false,
            lastUsedAt: "2026-12-12T08:00:00Z",
            kind: "extension",
            createdAt: "2026-12-10T22:00:00Z",
            expiresAt: "2027-01-09T22:00:00Z",
        },
    ],
    kept: [{ what: "ESPN leagues read for waiver advice (gone when we restart)", count: 2 }],
};
const answering = (status, body) => (page) =>
    page.route("**/api/v1/account", (route) =>
        route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) }),
    );
const ACCOUNT_STATES = {
    "signed-out": answering(401, { detail: "Missing or wrong API key." }),
    "signed-in": answering(200, ACCOUNT),
    "shared-key": answering(409, { detail: "This key isn't an account." }),
};

/** The playing time page: one riser, one faller, one with a new team. */
const ROLE = {
    playerId: "1",
    espnId: null,
    name: "Alexander Example-Longname",
    position: "WR",
    team: "SEA",
    way: "up",
    weeks: [11, 12],
    snapsBefore: 38,
    snapsNow: 71,
    targetsBefore: 3,
    targetsNow: 8.5,
    carriesBefore: 1,
    carriesNow: 2.5,
    leftEarly: [10],
};
const ROLES = {
    through: 12,
    enough: true,
    startersRest: false,
    rows: [ROLE, { ...ROLE, playerId: "2", name: "Sam Sample", position: "RB", way: "down" }],
    newTeam: [
        { playerId: "3", espnId: null, name: "Cal Moved", position: "TE", team: "NYG", games: 1 },
    ],
};
const withRoles = (page) =>
    page.route("**/api/v1/nfl/roles", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(ROLES) }),
    );

/** Chances near the goal line: two players, one with a long name. */
const zone = (carries, targets, touchdowns, club) => ({
    carries,
    targets,
    catches: targets,
    touchdowns,
    club,
});
const NEAR = {
    playerId: "1",
    espnId: null,
    name: "Alexander Example-Longname",
    position: "RB",
    team: "SEA",
    inside20: zone(59, 7, 15, 166),
    inside10: zone(38, 1, 11, 80),
    inside5: zone(29, 1, 10, 50),
};
const NEAR_GOAL = {
    season: 2026,
    through: 16,
    rows: [NEAR, { ...NEAR, playerId: "2", name: "Sam Sample", position: "WR" }],
};
const withNearGoal = (page) =>
    page.route("**/api/v1/near-goal*", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(NEAR_GOAL) }),
    );

/** With and without: one player's two teammates and the season's list. */
const SPLIT_SIDE = (games, points) => ({ games, points, targets: 6.5, carries: 1 });
const SPLIT_MAN = (playerId, name) => ({
    playerId,
    espnId: null,
    name,
    position: "WR",
    team: "SEA",
});
const SPLIT = {
    player: SPLIT_MAN("1", "Sam Sample"),
    teammate: undefined,
    withHim: SPLIT_SIDE(4, 10.5),
    withoutHim: SPLIT_SIDE(2, 30.1),
    weeksWith: [1, 2, 3, 4],
    weeksWithout: [5, 6],
};
const MATE = { ...SPLIT, player: SPLIT_MAN("2", "Alex Example") };
const withSplits = async (page) => {
    await page.route("**/api/v1/nfl/splits?**", (route) =>
        route.fulfill({
            contentType: "application/json",
            body: JSON.stringify({
                closed: null,
                rows: [{ player: SPLIT_MAN("1", "Sam Sample"), teammate: MATE }],
            }),
        }),
    );
    await page.route("**/api/v1/players/1/splits?**", (route) =>
        route.fulfill({
            contentType: "application/json",
            body: JSON.stringify({
                player: SPLIT_MAN("1", "Sam Sample"),
                teammates: [MATE],
                games: [1, 2, 3, 4, 5, 6].map((week) => ({
                    week,
                    points: week * 4,
                    targets: week,
                    carries: 0,
                    snaps: 70,
                    home: week % 2 === 0,
                    opponent: "KC",
                    leftEarly: false,
                })),
                home: SPLIT_SIDE(3, 16),
                away: SPLIT_SIDE(3, 12),
                closed: null,
            }),
        }),
    );
};

/** How offenses play: two teams, one with no last season. */
const FIGURES = {
    games: 15,
    plays: 63.4,
    pace: 30.1,
    passShare: 58.2,
    overExpected: 2.4,
    points: 24.6,
    sacks: 2.3,
    wrShare: 61,
    teShare: 22,
    rbShare: 17,
    firstBackShare: 55,
};
const OFFENSES = {
    season: 2026,
    through: 16,
    lastSeason: 2025,
    teams: [
        { team: "ARI", season: FIGURES, recent: FIGURES, lastSeason: FIGURES, sentence: null },
        {
            team: "BUF",
            season: { ...FIGURES, pace: 27.5, passShare: 51 },
            recent: FIGURES,
            lastSeason: null,
            sentence: "Scores the most points a game.",
        },
    ],
};
const withOffenses = (page) =>
    page.route("**/api/v1/offenses", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(OFFENSES) }),
    );

/** The account page with the alerts card's list of messages open: one that no phone took and
 * one past. */
const MESSAGE = {
    at: 1765749600,
    kind: "kickoff",
    title: "Fix your lineup by 1:00 PM",
    body: "Sam Sample is out. Start Alex Example (+8.4).",
    url: "/app/league/#lineup",
};
const MESSAGES = [
    { ...MESSAGE, until: 4102444800, sent: false },
    { ...MESSAGE, until: 1765753200, sent: true },
];
const withMessages = async (page) => {
    await answering(200, ACCOUNT)(page);
    const json = (body) => ({ contentType: "application/json", body: JSON.stringify(body) });
    await page.route("**/api/v1/alerts", (route) =>
        route.fulfill(
            json({ available: true, reason: null, publicKey: null, devices: 0, leagues: [] }),
        ),
    );
    await page.route("**/api/v1/alerts/messages", (route) =>
        route.fulfill(json({ messages: MESSAGES })),
    );
};

/** A league's waiver advice, as the server answers it. */
const player = (id, name, extra = {}) => ({
    playerId: id,
    name,
    position: "RB",
    team: "KC",
    injury: null,
    perGame: 10,
    projected: 11.5,
    ...extra,
});
const WAIVERS = {
    week: 6,
    budgetLeft: 74,
    projectionsAt: "2026-10-14T16:00:00Z",
    starters: ["1"],
    roster: [player("1", "Ann Starter"), player("2", "Ben Bench", { injury: "Out", team: null })],
    irReturns: [],
    streams: [],
    moves: [
        {
            add: player("9", "Cal Pickup", { position: "WR" }),
            drop: player("2", "Ben Bench", { team: null }),
            bid: 12,
            gain: 8.25,
        },
    ],
    trendingAt: "2026-10-14T17:30:00Z",
    trending: [
        {
            player: player("8", "Dee Hot", { position: "WR" }),
            adds: 12345,
            gain: 4.5,
            worthClaim: true,
            drop: player("2", "Ben Bench", { team: null }),
        },
        { player: player("7", "Eli Meh"), adds: 900, gain: 1.2, drop: null, worthClaim: false },
    ],
};
/** The waiver page with a league's advice on it: a key remembered, the form sent. */
const leagueShown = {
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(
                    new URL(route.request().url()).pathname.endsWith("/followed")
                        ? followedPlayers()
                        : WAIVERS,
                ),
            }),
        ),
    act: async (page) => {
        await page.evaluate(() =>
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            ),
        );
        await page.reload();
        await page.getByText("Use a league link instead").click();
        await page.getByLabel("Sleeper league link or number").fill("1180208371531350016");
        await page.getByLabel("Your Sleeper username").fill("someone");
        await page.getByRole("button", { name: "Use this league" }).click();
        await openTab(page, "Waivers");
        await page.getByRole("heading", { name: "Week 6 waiver moves" }).waitFor();
    },
};

/** Opens a League page by its name: straight from the buttons, or through "More". */
async function openTab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("button", { name: label, exact: true }).click();
}

/** The prep board with players, badges and a note: every view, the note editor open. */
const boardPlayer = (n, extra = {}) => ({
    playerId: `sleeper:${n}`,
    name: `Player ${n}`,
    position: ["QB", "RB", "WR", "TE", "K", "DEF"][n % 6],
    team: "KC",
    points: 300 - n,
    value: 120 - n * 3,
    valueRank: n,
    overallTier: Math.ceil(n / 4),
    positionTier: 1,
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    ...extra,
});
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
    players: [
        boardPlayer(1),
        boardPlayer(2, { label: "sleeper", adpGap: 20, adp: 22, adpChange: 6 }),
        boardPlayer(3, { label: "overvalued", adpGap: -15, adpChange: -4 }),
        ...Array.from({ length: 12 }, (_, i) => boardPlayer(i + 4)),
        boardPlayer(16, { name: "Hurt Target", overallTier: 0, positionTier: 0, injury: "IR" }),
        boardPlayer(17, { name: "Maybe Back", injury: "Questionable" }),
    ],
};
const NOTES = [
    { playerId: "sleeper:1", tag: "target", note: "my guy", updatedAt: "2026-12-16T00:00:00Z" },
    { playerId: "sleeper:3", tag: "avoid", note: "", updatedAt: "2026-12-16T00:00:00Z" },
    { playerId: "sleeper:4", tag: "sleeper", note: "", updatedAt: "2026-12-16T00:00:00Z" },
    { playerId: "sleeper:16", tag: "target", note: "", updatedAt: "2026-12-16T00:00:00Z" },
    { playerId: "sleeper:5", tag: "watch", note: "", updatedAt: "2026-12-16T00:00:00Z" },
];
const json = (body) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
});
const boardShown = (view) => ({
    prepare: async (page) => {
        await page.route("**/api/v1/board?**", (route) => route.fulfill(json(BOARD)));
        await page.route("**/api/v1/board/notes", (route) => route.fulfill(json(NOTES)));
    },
    act: async (page) => {
        await page.locator(".otb-tier").first().waitFor();
        if (view === "editor") {
            // A phone has no pencil: the note is written from the player view.
            const pencil = page.getByRole("button", { name: "Edit note on Player 1" });
            if (await pencil.isVisible()) await pencil.click();
            else {
                await page.getByRole("button", { name: "Player 1, player details" }).click();
                await page.getByRole("button", { name: "Write a note" }).click();
            }
        } else if (view === "league") await page.getByRole("button", { name: "Change" }).click();
        else if (view !== "tiers")
            await page.getByRole("button", { name: view, exact: true }).click();
    },
});
/** The draft rewind of a made-up league: the summary, the picks strip and every pick. */
const rewindTotals = (lineups, gain) => ({
    lineups,
    weeks: 17,
    realPoints: 1500,
    advisedPoints: 1500 + gain,
    gain,
    gainPerWeek: gain / 17,
    realPlace: 6,
    advisedPlace: 3,
    realWinRate: 0.48,
    advisedWinRate: 0.55,
    realPlayoffs: 0.4,
    advisedPlayoffs: 0.61,
    realTitle: 0.06,
    advisedTitle: 0.12,
});
const rewindPlayer = (id, points) => ({
    playerId: id,
    name: `Player ${id}`,
    position: "RB",
    nflTeam: "KC",
    seasonPoints: points,
    adviceValue: 100,
});
const REWIND = {
    season: "2025",
    week: "2025-W35",
    teams: 12,
    rounds: 15,
    seat: 4,
    strategy: "advice",
    oddsNote: null,
    scoring: "weekly",
    substitutions: 1,
    gone: 0,
    fellBack: 0,
    totals: { wire: rewindTotals("wire", 51), best: rewindTotals("best", -17) },
    picks: Array.from({ length: 15 }, (_, r) => {
        const agreed = r % 3 !== 1;
        return {
            pickNo: r * 12 + 4,
            round: r + 1,
            real: rewindPlayer(`r${r}`, 260 - r * 14),
            advised: agreed ? rewindPlayer(`r${r}`, 260 - r * 14) : rewindPlayer(`a${r}`, 300),
            agreed,
            valueGap: agreed ? 0 : 8 + r,
        };
    }),
};
const rewindShown = {
    prepare: async (page) => {
        await page.route("**/api/v1/rewind", (route) => route.fulfill(json(["2025"])));
        await page.route("**/api/v1/rewind/sleeper/drafts**", (route) =>
            route.fulfill(
                json([
                    {
                        draftId: "1250000000000000001",
                        season: "2025",
                        name: "Sunday Night League",
                        startedAt: 1756252800000,
                        week: "2025-W35",
                        draftType: "snake",
                        mock: false,
                        teams: 12,
                        rounds: 15,
                        problem: null,
                    },
                ]),
            ),
        );
        await page.route("**/api/v1/rewind/sleeper/1250**", (route) => route.fulfill(json(REWIND)));
    },
    act: async (page) => {
        await page.evaluate(() =>
            globalThis.localStorage.setItem("ontheclock.rewind.user.v1", "someone"),
        );
        await page.reload();
        await page.getByRole("button", { name: /Sunday Night League/ }).click();
        await page.getByText("Where the advice differed").waitFor();
    },
};
/** The rewind page before any season's files are on the server: one plain line. */
const rewindNone = {
    prepare: async (page) => {
        await page.route("**/api/v1/rewind", (route) => route.fulfill(json([])));
    },
    act: async (page) => {
        await page.getByText("Replays aren't ready yet").waitFor();
    },
};
/** The lineup record with a right, a wrong and a replaced-out swap, a pickup, long names. */
const lineupRecord = {
    prepare: async (page) => {
        await savedKey(page);
        await page.addInitScript(() => {
            const league = { leagueId: "1180000000000000777", username: "someone" };
            globalThis.localStorage.setItem("ontheclock.league.v1", JSON.stringify(league));
            globalThis.localStorage.setItem("ontheclock.league.platform.v1", "sleeper");
        });
        const man = (playerId, name) => ({ playerId, name, position: "WR", team: "BUF" });
        const swap = (playerId, out, verdict, made) => ({
            start: man(playerId, "Amon-Ra St. Brown"),
            sit: man(`${playerId}s`, "Marquez Valdes-Scantling"),
            expected: 2.4,
            out,
            made,
            startPoints: 14.2,
            sitPoints: 6.1,
            difference: 8.1,
            verdict,
        });
        const record = {
            season: 2027,
            missing: [3],
            total: {
                advised: 2,
                right: 1,
                wrong: 1,
                level: 0,
                unknown: 0,
                made: 1,
                points: 1.1,
                outReplaced: 1,
                outPoints: 14.2,
            },
            weeks: [
                {
                    week: 4,
                    state: "graded",
                    swaps: [
                        swap("1", false, "right", true),
                        swap("2", false, "wrong", false),
                        swap("3", true, "right", true),
                    ],
                },
            ],
        };
        await page.route("**/advice-record", (route) => route.fulfill(json(record)));
        const pickups = {
            season: 2027,
            scored: true,
            pickups: [
                {
                    week: 3,
                    add: man("4", "Christian Kirkpatrick-Washington"),
                    drop: man("5", "Marquez Valdes-Scantling"),
                    points: -12.4,
                    weeks: 4,
                    by: "other",
                    lost: true,
                },
            ],
            total: { advised: 1, made: 0, madePoints: 0, scored: 0, allPoints: 0, lost: 1 },
        };
        await page.route("**/pickup-record", (route) => route.fulfill(json(pickups)));
    },
    act: async (page) => {
        await page.getByText("2 swaps are too few to judge by.").waitFor();
    },
};
/** The strategies page with a row and both folds open. */
const strategiesOpen = {
    prepare: async (page) => {
        const body = readFileSync(
            join(root, "../backend/src/ontheclock/showcase/strategies.json"),
            "utf8",
        );
        await page.route("**/api/v1/strategies", (route) =>
            route.fulfill({ status: 200, contentType: "application/json", body }),
        );
    },
    act: async (page) => {
        await page.locator(".otg-row > summary").first().click();
        await page.locator(".otg-fold > summary").first().click();
        await page.locator(".otg-fold > summary").nth(1).click();
        await page.waitForTimeout(150);
    },
};
/** A made cheat sheet: white paper on a dark page too, with no draft spot set, so the menu
 * that asks for one is on it. */
const SHEET = JSON.parse(readFileSync(join(root, "tests/fixtures/sheet-12x16.json"), "utf8"));
const sheetShown = {
    prepare: async (page) => {
        // A starred player, so the sheet's head holds "Print my list" to be read too.
        await page.route("**/api/v1/board/notes", (route) =>
            route.fulfill(json([{ playerId: SHEET.board[0].playerId, tag: "target", note: "" }])),
        );
        await page.route("**/api/v1/sheet?*", (route) =>
            route.fulfill(
                json({
                    snapshot: {
                        version: 1,
                        picksMade: 0,
                        context: {
                            season: "2027",
                            settings: {
                                teams: SHEET.teams,
                                rounds: 16,
                                draftType: "snake",
                                reversalRound: 0,
                            },
                            slotToManagerId: Object.fromEntries(
                                Array.from({ length: SHEET.teams }, (_, i) => [i + 1, `m${i + 1}`]),
                            ),
                            tradedPicks: [],
                            managers: [],
                            roster: {
                                slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1 },
                                positionLimits: {},
                            },
                        },
                    },
                    advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
                    availability: SHEET.availability,
                    noOddsBecause: null,
                    board: SHEET.board,
                }),
            ),
        );
    },
    act: async (page) => {
        await page.getByRole("button", { name: "Make my sheet" }).click();
        await page.getByText("Choose your spot").waitFor();
        await page.getByRole("checkbox", { name: "Print my list" }).waitFor();
        // The row under the pointer is read too: it must keep the paper's color.
        await page.locator(".cs-windows tbody tr").first().hover();
    },
};
/** The early picks page with its list, movers and your own players marked. */
const earlyShown = {
    prepare: (page) =>
        page.route("**/api/v1/early-picks**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(EARLY_PICKS),
            }),
        ),
    act: (page) => page.getByRole("heading", { name: "Round 1" }).waitFor(),
};
/** The Steady page with a made-up league's list, a team line and one player's games open. */
const steadyShown = {
    prepare: (page) =>
        page.route("**/api/v1/**/steady?**", (route) =>
            route.fulfill({
                contentType: "application/json",
                body: JSON.stringify({
                    scored: true,
                    weeks: 9,
                    fewest: 6,
                    position: "RB",
                    marks: [10, 15, 20],
                    starters: 24,
                    team: "steadier",
                    season: 2026,
                    last: false,
                    seasons: [2025, 2026],
                    started: true,
                    countedIn: "half",
                    players: ["Ada Example-Longname", "Bo Sample"].map((name, i) => ({
                        playerId: `p${i}`,
                        name,
                        team: "KC",
                        mine: i === 0,
                        games: 6,
                        missed: 1,
                        median: 12.4,
                        low: 8,
                        high: 17,
                        best: 24.5,
                        worst: -1,
                        reached: [4, 2, 1],
                        starterWeeks: 3,
                        played: [1, 2, 3, 4, 5, 6].map((week) => ({
                            week,
                            points: week * 4 - 5,
                            fewSnaps: week === 1,
                        })),
                    })),
                }),
            }),
        ),
    act: async (page) => {
        await page.getByText("His games").first().click();
        await page.getByRole("table").waitFor();
    },
};

/** Who is it? with made-up players, played through: a miss, then the answer. */
const puzzleSolved = {
    prepare: (page) =>
        page.route("**/api/v1/puzzle**", (route) =>
            route.fulfill({ contentType: "application/json", body: JSON.stringify(PUZZLE) }),
        ),
    act: async (page) => {
        for (const name of ["Bo Sample", "Ada Example"]) {
            await page.getByRole("searchbox").fill(name);
            await page.getByRole("searchbox").press("Enter");
        }
        await page.getByRole("button", { name: "Share" }).waitFor();
    },
};

/** The dynasty trade page with its chart and a checked trade. */
const DYNASTY_VALUES = {
    format: "1qb",
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "ppr startups 2021-2024",
    players: Array.from({ length: 40 }, (_, i) => ({
        playerId: `p${i}`,
        name: i === 0 ? "Bijan Robinson" : i === 1 ? "Ja'Marr Chase" : `Player Number ${i}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        place: i + 1,
        value: Math.round(300 * Math.exp(-(i + 1) / 47)),
        // Some rose, some fell, one is new: the badges and the Movers view.
        ...(i === 39
            ? { change: { places: null, value: null, new: true } }
            : i % 3 === 0
              ? { change: { places: (i % 2 === 0 ? 1 : -1) * (i + 3), value: i % 2 ? -8 : 8 } }
              : {}),
    })),
    changeDays: 30,
    countingSince: "2026-12-28",
    picks: [1, 2, 3, 4].flatMap((round) =>
        [null, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map((slot) => ({
            round,
            slot,
            value: Math.round(100 / round),
        })),
    ),
    margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
    evenLead: 0.1,
};
const DYNASTY_TRADE = {
    format: "1qb",
    sides: [
        { items: [{ label: "Bijan Robinson", value: 294, playerId: "p0" }], total: 294 },
        { items: [{ label: "Ja'Marr Chase", value: 288, playerId: "p1" }], total: 288 },
    ],
    favored: null,
    lead: 0.02,
    rightShare: null,
    unknown: [],
};
const dynastyShown = {
    prepare: (page) =>
        page.route("**/api/v1/dynasty/**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(
                    route.request().method() === "POST" ? DYNASTY_TRADE : DYNASTY_VALUES,
                ),
            }),
        ),
    act: async (page) => {
        await page.getByRole("button", { name: "Check a trade" }).click();
        for (const [side, name] of [
            [0, "Bijan Robinson"],
            [1, "Ja'Marr Chase"],
        ]) {
            await page
                .getByRole("button", { name: /^Add a player/ })
                .nth(side)
                .click();
            await page.getByPlaceholder("Name").last().fill(name.split(" ")[1]);
            await page
                .getByRole("button", { name: new RegExp(name) })
                .first()
                .click();
        }
        await page.getByRole("button", { name: "Check the trade" }).click();
        await page.getByText(/About even/).waitFor();
        // On a phone no table may be wider than its card, so every value is in view.
        const wide = await page.evaluate(() =>
            globalThis.innerWidth > 520
                ? []
                : [...document.querySelectorAll("table")]
                      .filter((t) => t.scrollWidth > t.clientWidth + 1)
                      .map(
                          (t) =>
                              `${t.getAttribute("aria-label")}: ${t.scrollWidth} > ${t.clientWidth}`,
                      ),
        );
        if (wide.length > 0)
            throw new Error(`dynasty tables too wide on a phone: ${wide.join("; ")}`);
        await page.getByRole("button", { name: "Player values" }).waitFor();
    },
};

/** The rankings page with made players: one game over, one playing, a gap, a move up. */
const rankingsShown = {
    prepare: (page) =>
        page.route("**/api/v1/rankings**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify({
                    week: 4,
                    weeks: 1,
                    projectionsAt: null,
                    closed: null,
                    players: Array.from({ length: 60 }, (_, i) => ({
                        rank: i + 1,
                        playerId: `p${i}`,
                        name: i === 0 ? "Bartholomew Featherstonehaugh" : `Player Number ${i}`,
                        position: ["RB", "WR", "TE"][i % 3],
                        team: "KC",
                        injury: i === 2 ? "Questionable" : null,
                        opponent: "DEN",
                        home: i % 2 === 0,
                        kickoff: "2026-10-04T17:00:00Z",
                        state: i === 1 ? "over" : i === 3 ? "playing" : "upcoming",
                        points: i < 5 ? 25 - i : 18 - i / 5,
                        scored: i === 1 || i === 3 ? 12.4 : null,
                        move: i % 4 === 0 ? 2 : i % 4 === 1 ? -3 : null,
                    })),
                }),
            }),
        ),
    act: async (page) => {
        await page.getByText("Bartholomew Featherstonehaugh").waitFor();
        const wide = await page.evaluate(
            () => document.documentElement.scrollWidth - globalThis.innerWidth,
        );
        if (wide > 0) throw new Error(`the rankings page scrolls sideways by ${wide} px`);
    },
};

/** How long he is out, with a made curve, a group too small to draw and a hurt player. */
const timeOutShown = {
    prepare: (page) =>
        page.route("**/api/v1/time-out**", (route) => {
            const group = { cases: 412, back: [0.3, 0.55, 0.7, 0.8, 0.86, 0.9], again: 0.3 };
            return route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify({
                    first: 2013,
                    last: 2025,
                    parts: [{ part: "hamstring", label: "Hamstring" }],
                    part: "hamstring",
                    position: "ALL",
                    everyone: group,
                    offReserve: group,
                    onReserve: { cases: 9, back: null, again: null },
                    hurt: [
                        {
                            playerId: "p1",
                            name: "Bartholomew Featherstonehaugh",
                            position: "RB",
                            team: "KC",
                            injury: "Questionable",
                            part: "hamstring",
                        },
                    ],
                }),
            });
        }),
    act: async (page) => {
        await page.getByRole("heading", { name: "Hamstring: everyone" }).waitFor();
        const wide = await page.evaluate(
            () => document.documentElement.scrollWidth - globalThis.innerWidth,
        );
        if (wide > 0) throw new Error(`the page scrolls sideways by ${wide} px`);
    },
};

/** The dynasty page's movers, one row opened to the player's line. */
const moversShown = {
    prepare: (page) =>
        page.route("**/api/v1/dynasty/**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(
                    route.request().url().includes("/history")
                        ? {
                              playerId: "p0",
                              format: "1qb",
                              points: [
                                  { day: "2026-12-28", value: 250, place: 4 },
                                  { day: "2027-01-12", value: 270, place: 2 },
                                  { day: "2027-01-27", value: 294, place: 1 },
                              ],
                          }
                        : DYNASTY_VALUES,
                ),
            }),
        ),
    act: async (page) => {
        await page.getByRole("button", { name: "Movers" }).click();
        await page
            .getByRole("button", { name: /^Line for / })
            .first()
            .click();
        await page.locator(".otdy-spark").waitFor();
        const over = await page.evaluate(
            () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        if (over > 1) throw new Error(`the movers are ${over} px wider than the screen`);
    },
};

/** The trades page with a made-up league's graded moves: pictures, charts, leaderboard. */
const tradesShown = {
    prepare: async (page) => {
        await page.route("https://sleepercdn.com/**", (route) =>
            route.fulfill({ status: 200, contentType: "image/svg+xml", body: SILHOUETTE }),
        );
        await page.route("**/api/v1/sleeper/leagues/**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(
                    route.request().url().includes("/activity") ? leagueActivity() : TRADES_CARD,
                ),
            }),
        );
    },
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await page.reload();
        await openTab(page, "Trades and pickups");
        await page.getByRole("heading", { name: "League leaderboard" }).waitFor();
    },
};

const RIVALRIES = {
    teams: [1, 2, 3],
    pairs: [
        {
            teamA: 1,
            teamB: 2,
            winsA: 4,
            winsB: 1,
            ties: 0,
            pointsA: 2010.5,
            pointsB: 1822.25,
            streak: 3,
        },
        {
            teamA: 1,
            teamB: 3,
            winsA: 1,
            winsB: 3,
            ties: 1,
            pointsA: 1500,
            pointsB: 1650.75,
            streak: -2,
        },
        { teamA: 2, teamB: 3, winsA: 2, winsB: 0, ties: 0, pointsA: 900, pointsB: 800, streak: 2 },
    ],
    closest: [
        { season: 2025, week: 4, teamA: 1, teamB: 2, pointsA: 99, pointsB: 99.5, margin: 0.5 },
    ],
    blowouts: [
        { season: 2026, week: 2, teamA: 3, teamB: 1, pointsA: 150, pointsB: 60, margin: 90 },
    ],
    games: 14,
    seasons: 2,
    leftOut: 3,
    myTeam: null,
    readAt: null,
};
/** Injury luck with one team opened. */
const injuryShown = {
    prepare: (page) => answerAll(page, true),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await page.reload();
        await openTab(page, "Injury luck");
        await page.getByRole("button", { expanded: false, name: /pts/ }).first().click();
        await page.getByRole("heading", { name: "The unluckiest week" }).waitFor();
    },
};
/** The Rivalries tab with a league's records on it. */
const rivalriesShown = {
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(RIVALRIES),
            }),
        ),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await page.reload();
        await openTab(page, "Rivalries");
        await page.getByRole("heading", { name: "Biggest blowouts" }).waitFor();
    },
};

/** Both lineups of a matchup side by side, the benches open. */
const bothShown = {
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) => {
            const { pathname } = new URL(route.request().url());
            if (pathname.endsWith("/lineup/matchup")) return route.fulfill({ json: bothLineups() });
            if (pathname.endsWith("/lineup")) return route.fulfill({ json: lineupAdvice() });
            return route.fulfill({ status: 503, json: {} });
        }),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await page.reload();
        await page.getByRole("button", { name: "Lineup", exact: true }).click();
        await page.getByRole("button", { name: "See both lineups" }).click();
        await page.getByRole("table", { name: "Starters" }).waitFor();
        await page.getByText("Both benches").click();
        // The fold fades in; half faded, its small text has too little contrast.
        await page
            .locator("details[open] .otvs-table")
            .evaluate((table) => table.getAnimations().forEach((fade) => fade.finish()));
    },
};

/** The same, stepped on to another game of the league (#2005). */
const rivalShown = {
    prepare: async (page) => {
        await bothShown.prepare(page);
        await page.route("**/api/v1/sleeper/leagues/*/lineup?*", (route) =>
            route.fulfill({ json: { ...lineupAdvice(), ...otherGames() } }),
        );
    },
    act: async (page) => {
        await bothShown.act(page);
        await page.getByRole("button", { name: "Next game" }).click();
        await page.getByRole("button", { name: "Back to your game" }).waitFor();
        await page.getByRole("table", { name: "Starters" }).waitFor();
    },
};

/** This week while a game is on, with "Just now" under the score (#2007). */
const justNowShown = {
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) => {
            const { pathname } = new URL(route.request().url());
            const { lineup, both } = justNow();
            if (pathname.endsWith("/lineup/matchup")) return route.fulfill({ json: both });
            if (pathname.endsWith("/lineup")) return route.fulfill({ json: lineup });
            return route.fulfill({ status: 503, json: {} });
        }),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await page.reload();
        await page.getByRole("button", { name: "This week", exact: true }).click();
        await page.getByRole("button", { name: "Show all" }).click();
        // As in "compare two": the card's link is pressed anywhere on its card.
        await page.locator(".otl-seeboth").evaluate((e) => e.remove());
    },
};

/** One NFL game's sheet, with a long name in it, from the game's own address. */
const nflGameShown = {
    prepare: async (page) => {
        await bothShown.prepare(page);
        await page.route("**/api/v1/nfl/games**", (route) => {
            const { pathname } = new URL(route.request().url());
            const one = pathname.startsWith("/api/v1/nfl/games/");
            return route.fulfill({ json: one ? nflBox() : nflGames() });
        });
        await page.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
    },
    act: async (page) => {
        await page.locator("dialog.otl-box table").first().waitFor();
        await page.waitForTimeout(400);
    },
};

/** "Compare two of your players" under the best lineup, with two chosen (#1605). */
const compareShown = {
    prepare: bothShown.prepare,
    act: async (page) => {
        await bothShown.act(page);
        await page.getByRole("button", { name: "Back" }).click();
        const fold = page.locator("details.otl-any");
        await fold.locator("summary").click();
        const faces = fold.locator(".otl-any-faces button[aria-pressed]");
        await faces.nth(0).click();
        await faces.nth(1).click();
        await fold.locator("table").waitFor();
        // The matchup card's link is pressed anywhere on its card (a ::after), which the size
        // check can't see; the card is not what is looked at here.
        await page.locator(".otl-seeboth").evaluate((e) => e.remove());
        // The other folds' tables are drawn as they open: open them now, and let them fade in.
        await page.evaluate(() => {
            for (const other of document.querySelectorAll("details")) other.open = true;
        });
        await page.waitForTimeout(600);
    },
};

/** "Who should I start?" answered: a doubt, rain, and one who can't be started. */
const startRow = (playerId, name, team, projected, more) => ({
    playerId,
    name,
    position: "WR",
    team,
    opponent: "BUF",
    home: true,
    kickoff: "2026-11-08T18:00:00Z",
    injury: null,
    projected,
    counted: null,
    rain: null,
    why: null,
    ...more,
});
const luckLine = (playerId, name, position, team, touchdowns, expected) => ({
    playerId,
    name,
    position,
    team,
    games: 11,
    touchdowns,
    expected,
    difference: touchdowns - expected,
    points: 182.4,
    expectedPoints: 164.1,
});
const move = (playerId, name, before, after) => ({
    playerId,
    name,
    position: "WR",
    before,
    after,
    day: "2027-03-14",
    points: 182.4,
    place: 12,
    targetShare: 0.31,
    carryShare: 0,
});
const movesShown = {
    prepare: (page) =>
        page.route("**/api/v1/club-changes", (route) =>
            route.fulfill({
                json: {
                    since: "2027-03-20",
                    season: 2026,
                    changes: [
                        move("1", "Alexander Longname-Fieldingham", "NYJ", "KC"),
                        move("2", "Bo Wide", "SF", null),
                    ],
                },
            }),
        ),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        await page.reload();
        await page.getByRole("heading", { name: "March 14, 2027" }).waitFor();
    },
};
const depthShown = {
    prepare: (page) =>
        page.route("**/api/v1/depth-changes?**", (route) =>
            route.fulfill({
                json: {
                    since: "2027-03-01",
                    changes: [
                        {
                            day: "2027-03-14",
                            playerId: "1",
                            name: "Alexander Longname-Fieldingham",
                            position: "RB",
                            club: "KC",
                            wasClub: "NYJ",
                            before: 2,
                            after: 1,
                        },
                    ],
                },
            }),
        ),
    act: movesShown.act,
};
// Player news (#2875): a change of each kind, one of them on the ESPN team of a made-up league.
const news = (id, name, day, fact) => ({
    day,
    playerId: id,
    espnId: Number(id),
    name,
    position: "WR",
    team: "KC",
    known: true,
    facts: [fact],
});
const newsShown = {
    prepare: async (page) => {
        const mine = { playerId: "11", name: "Alexander Longname-Fieldingham", position: "WR" };
        const routes = {
            "**/api/v1/today?**": {
                today: "2027-10-12",
                days: 7,
                missing: ["adds"],
                rows: [
                    news("12", "Bo Wide", "2027-10-12", {
                        kind: "injury",
                        before: "Questionable",
                        after: "Out",
                    }),
                    news("11", mine.name, "2027-10-12", {
                        kind: "club",
                        before: "NYJ",
                        after: "KC",
                    }),
                    news("13", "Cal Field", "2027-10-11", {
                        kind: "snaps",
                        before: "41",
                        after: "78",
                    }),
                ],
            },
            "**/api/v1/practice/espn-leagues": [
                {
                    leagueId: "111",
                    name: "Office League",
                    season: 2027,
                    teams: 10,
                    drafted: true,
                    readAgeSeconds: 60,
                },
            ],
            "**/api/v1/espn/leagues/111/trade-league**": {
                week: 6,
                weeksCounted: 5,
                weeklySource: "Sleeper",
                projectionsAt: null,
                deadlineAt: null,
                deadlineWeek: null,
                keepsPlayers: false,
                maxPlayers: 16,
                teams: [
                    {
                        teamId: "1",
                        label: "Your team",
                        mine: true,
                        record: "3-2",
                        reserve: [],
                        tendency: null,
                        players: [{ ...mine, team: "KC", injury: null, rosPoints: 100 }],
                    },
                ],
            },
        };
        for (const [url, json] of Object.entries(routes)) {
            await page.route(url, (route) => route.fulfill({ json }));
        }
    },
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        await page.reload();
        await page.getByText("Yours", { exact: true }).waitFor();
    },
};
const luckShown = {
    prepare: (page) =>
        page.route("**/api/v1/touchdown-luck?**", (route) =>
            route.fulfill({
                json: {
                    season: 2026,
                    throughWeek: 15,
                    more: [
                        luckLine("1", "Alexander Longname-Fieldingham", "RB", "KC", 14, 8.3),
                        luckLine("2", "Bo Wide", "WR", "PHI", 9, 6.8),
                    ],
                    fewer: [luckLine("3", "Cy Tight", "TE", "SF", 2, 5.4)],
                },
            }),
        ),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        await page.reload();
        await page.getByRole("heading", { name: "Scored fewer" }).waitFor();
    },
};
const startShown = {
    prepare: (page) =>
        page.route("**/api/v1/start?**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify({
                    week: 9,
                    message: null,
                    asOf: null,
                    rainPending: false,
                    players: [
                        startRow("1", "Player One", "KC", 14.2),
                        startRow("2", "Player Two With A Longer Name", "SF", 12.4, {
                            counted: 7.8,
                            injury: "Questionable",
                            rain: "Santa Clara",
                        }),
                        startRow("3", "Player Three", "DET", null, { why: "bye", opponent: null }),
                    ],
                }),
            }),
        ),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        await page.reload();
        await page.getByRole("heading", { name: "Start Player One." }).waitFor();
    },
};

/** This week's preview, opened from the matchup card. */
const previewShown = {
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) => {
            const { pathname } = new URL(route.request().url());
            if (pathname.endsWith("/preview")) return route.fulfill({ json: weekPreview() });
            if (pathname.endsWith("/lineup")) return route.fulfill({ json: lineupAdvice() });
            return route.fulfill({ status: 503, json: {} });
        }),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
            );
        });
        await page.reload();
        // The card's two links end it on one line.
        await page.locator(".otl-seeboth").waitFor();
        await page.getByRole("button", { name: "Read the preview" }).waitFor();
        const apart = await page.evaluate(() => {
            const [a, b] = [".otl-preview-link", ".otl-seeboth"].map((one) => {
                const box = document.querySelector(one).getBoundingClientRect();
                return box.top + box.height / 2;
            });
            return Math.abs(a - b);
        });
        if (apart > 2) throw new Error(`the matchup card's two links stand ${apart} px apart`);
        await page.getByRole("button", { name: "Read the preview" }).click();
        // The matchup card's other link is pressed anywhere on its card (a ::after), which the
        // size check can't see; the card is behind the preview here.
        await page.locator(".otl-seeboth").evaluate((e) => e.remove());
        await page.getByRole("table", { name: "Where it is decided" }).waitFor();
        await page
            .locator("dialog.otl-pre")
            .evaluate((e) => Promise.all(e.getAnimations().map((a) => a.finished)));
    },
};

/** The scouting page with a (synthetic) 12-team report on it. */
const scoutingShown = {
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                body: readFileSync(new URL("../fixtures/scouting-report.json", import.meta.url)),
            }),
        ),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            // "Your league" names the Sleeper league to scout.
            globalThis.localStorage.setItem(
                "ontheclock.setup.v1",
                JSON.stringify({ source: { kind: "sleeper", id: "1180208371531350016" } }),
            );
        });
        await page.reload();
        await page.getByRole("heading", { name: /^Read \d+ past season/ }).waitFor();
    },
};

/** Scouting in a league with no earlier draft: with a forecast of round 1 to open on, or
 * with nothing yet. */
const scoutingNew = (forecast) => ({
    prepare: (page) =>
        page.route("**/api/v1/sleeper/leagues/**", (route) => {
            const report = JSON.parse(
                readFileSync(new URL("../fixtures/scouting-report.json", import.meta.url), "utf8"),
            );
            const none = { seasons: 0, habits: [], noPattern: [] };
            const leaguemates = report.leaguemates.map((mate) => ({
                ...mate,
                ...none,
                earlyPicks: forecast ? mate.earlyPicks : [],
            }));
            return route.fulfill({ json: { ...report, seasonsRead: [], leaguemates } });
        }),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.setup.v1",
                JSON.stringify({ source: { kind: "sleeper", id: "1180208371531350016" } }),
            );
        });
        await page.reload();
        await (
            forecast
                ? page.getByText(/^This league has no earlier draft/)
                : page.getByRole("link", { name: "Practice against this league" })
        ).waitFor();
    },
});

/** The scouting page on its ESPN side: two leagues the extension sent, a report kept. */
const scoutingEspnShown = {
    prepare: (page) =>
        page.route("**/api/v1/espn/leagues**", (route) => {
            const report = JSON.parse(
                readFileSync(new URL("../fixtures/scouting-report.json", import.meta.url), "utf8"),
            );
            const listed = route.request().url().endsWith("/api/v1/espn/leagues");
            const body = listed
                ? [
                      {
                          leagueId: "111",
                          season: 2026,
                          readAt: "2026-12-15T00:00:00Z",
                          teams: 12,
                          slots: {},
                      },
                      {
                          leagueId: "222",
                          season: 2026,
                          readAt: "2026-12-15T00:00:00Z",
                          teams: 10,
                          slots: {},
                      },
                  ]
                : { ...report, platform: "espn", readAt: new Date().toISOString() };
            return route.fulfill({
                status: 200,
                contentType: "application/json",
                body: JSON.stringify(body),
            });
        }),
    act: async (page) => {
        await page.evaluate(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem(
                "ontheclock.setup.v1",
                JSON.stringify({ source: { kind: "espn", id: "111" } }),
            );
        });
        await page.reload();
        await page.getByRole("heading", { name: /^Read \d+ past season/ }).waitFor();
    },
};

/** A browser that has a key saved, as a returning person's does: the draft page, not the front page. */
const savedKey = (page) =>
    page.addInitScript(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "e2e-token-0123456789", draftId: null, slots: {} }),
        ),
    );

const DESKTOP = { viewport: { width: 1440, height: 900 } };
const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
const SMALL_PHONE = { viewport: { width: 360, height: 780 }, hasTouch: true, isMobile: true };

/** axe's findings on `url` (within `selector`, or the whole page), as lines.
 * `prepare(page)` runs before the page loads (to answer its API calls), `act(page)`
 * after (to fill in a form). A whole page must also fit the screen's width (nothing
 * to scroll sideways), and a fact on the account page must have room to be read. */
async function audit(browser, url, device, selector, prepare = null, act = null) {
    const page = await browser.newPage(device);
    page.setDefaultTimeout(WAIT);
    try {
        if (prepare !== null) await prepare(page);
        await page.goto(url);
        await page.waitForTimeout(250);
        if (act !== null) await act(page);
        const layout = await page.evaluate(
            (scope) => [
                ...(scope === null &&
                document.documentElement.scrollWidth > globalThis.innerWidth + 1
                    ? [
                          `layout: the page is ${document.documentElement.scrollWidth} px wide on a ${globalThis.innerWidth} px screen`,
                      ]
                    : []),
                // Content pushed off the left edge can't be scrolled to at all.
                ...[...document.querySelectorAll("body *")]
                    .filter(
                        (element) => scope === null && element.getBoundingClientRect().left < -1,
                    )
                    .filter(
                        // Not inside a row that scrolls sideways (the League page's tabs): a
                        // scrolled row hides its first items off the left, but they scroll back.
                        (element) => {
                            for (
                                let box = element.parentElement;
                                box !== null;
                                box = box.parentElement
                            ) {
                                const overflow = globalThis.getComputedStyle(box).overflowX;
                                if (
                                    box !== document.body &&
                                    box !== document.documentElement &&
                                    (overflow === "auto" || overflow === "scroll")
                                )
                                    return false;
                            }
                            return true;
                        },
                    )
                    .slice(0, 3)
                    .map(
                        (element) =>
                            `layout: a ${element.tagName.toLowerCase()} starts ${Math.round(-element.getBoundingClientRect().left)} px off the left edge`,
                    ),
                ...[...document.querySelectorAll(".ota-facts:not(.ota-counts) dd")]
                    .filter((dd) => dd.getBoundingClientRect().width < 120)
                    .map(
                        (dd) =>
                            `layout: "${dd.textContent.slice(0, 20)}" is squeezed to ${Math.round(dd.getBoundingClientRect().width)} px`,
                    ),
            ],
            selector,
        );
        await still(page);
        await unpin(page);
        await page.addScriptTag({ content: axeSource });
        const result = await page.evaluate(
            ({ scope, rules }) =>
                globalThis.axe.run(scope ? document.querySelector(scope) : document, {
                    runOnly: rules,
                }),
            { scope: selector, rules: AXE_RULES },
        );
        const found = result.violations.flatMap((violation) =>
            violation.nodes.map((node) => `${violation.id} at ${node.target.join(" ")}`),
        );
        const small = await page.evaluate(
            ({ scope, touch }) =>
                [
                    ...document.querySelectorAll(
                        `${scope ?? "body"} :is(button, a, select, summary, input)`,
                    ),
                ]
                    // A checkbox inside its label is hit anywhere on the label (audit.mjs
                    // counts it the same way).
                    .map((element) => {
                        const hit = element.matches("input[type=checkbox]")
                            ? (element.closest("label") ?? element)
                            : element;
                        return [element, hit.getBoundingClientRect()];
                    })
                    .filter(([, box]) => box.width > 0)
                    .filter(([, box]) => box.width < 24 || box.height < (touch ? 40 : 24))
                    .map(
                        ([element, box]) =>
                            `${element.tagName.toLowerCase()} "${(element.textContent ?? "").trim().slice(0, 24)}" is ${Math.round(box.width)}x${Math.round(box.height)}`,
                    ),
            { scope: selector, touch: device === PHONE },
        );
        // An iPhone zooms in on a box with text under 16 px (#1222): none on a touch screen.
        const zooming = !device.hasTouch
            ? []
            : await page.evaluate(() =>
                  [
                      ...document.querySelectorAll(
                          '#app :is(input:not([type="checkbox"], [type="radio"]), select, textarea)',
                      ),
                  ]
                      .filter((box) => box.getBoundingClientRect().width > 0)
                      .filter((box) => parseFloat(globalThis.getComputedStyle(box).fontSize) < 16)
                      .map(
                          (box) =>
                              `ios-zoom: a ${box.tagName.toLowerCase()} "${box.getAttribute("aria-label") ?? box.getAttribute("name") ?? box.id}" is ${globalThis.getComputedStyle(box).fontSize}`,
                      ),
              );
        // Fields fit what goes in them (#1236), and nothing moves when asked not to.
        const fields = await page.evaluate(() => {
            const text = document.createElement("canvas").getContext("2d");
            return [
                ...document.querySelectorAll(
                    '#app :is(input:not([type="checkbox"], [type="radio"], [type="file"]), select, textarea)',
                ),
            ]
                .filter((box) => box.getBoundingClientRect().width > 0)
                .flatMap((box) => {
                    const wide = box.getBoundingClientRect().width;
                    const style = globalThis.getComputedStyle(box);
                    text.font = style.font;
                    const needs =
                        box.tagName === "SELECT"
                            ? text.measureText(box.selectedOptions[0]?.textContent ?? "").width +
                              parseFloat(style.paddingLeft) +
                              parseFloat(style.paddingRight)
                            : 0;
                    const name = `${box.tagName.toLowerCase()} "${box.getAttribute("aria-label") ?? box.id}"`;
                    return [
                        ...(wide > 421 ? [`fields: a ${name} is ${Math.round(wide)} px wide`] : []),
                        ...(needs > wide + 1
                            ? [
                                  `fields: a ${name} cuts its choice "${box.selectedOptions?.[0]?.textContent}" needs ${Math.round(needs)} has ${Math.round(wide)}`,
                              ]
                            : []),
                    ];
                });
        });
        await page.emulateMedia({ reducedMotion: "reduce", colorScheme: page.colorScheme });
        await page.waitForTimeout(250); // a slide that began before the request ends
        const moving = await page.evaluate(() =>
            document
                .getAnimations()
                // The draft panel keeps its slow loading spinner; it is not part of #1236.
                .filter((a) => a.animationName !== "otc-spin")
                // Nor is what lies in a closed fold: nobody sees it, and Chromium leaves its
                // animations as they were until the fold opens.
                .filter((a) => a.effect?.target?.checkVisibility() ?? true)
                .map((a) => `motion: ${a.animationName ?? a.transitionProperty} still moves`),
        );
        return [
            ...layout,
            ...fields,
            ...moving,
            ...zooming,
            ...found,
            ...small.map((line) => `target-size: ${line}`),
        ];
    } finally {
        await page.close();
    }
}

/** How many audits run at once, on the four processors of its CI job. */
const LANES = 5;

async function main(colorScheme) {
    for (const built of ["dist/demo/index.html", "dist/dashboard/index.html"])
        check(existsSync(join(root, built)), `${built} has been built`);
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"));
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    const openPage = browser.newPage.bind(browser);
    browser.newPage = async (options = {}) => {
        const page = await openPage({ colorScheme, ...CALM, ...options });
        page.colorScheme = colorScheme;
        return page;
    };
    console.log(`Colour scheme: ${colorScheme}`);
    try {
        const problems = [];
        let screens = 0;
        // Audits run LANES at a time: most of each is waiting for the page to settle.
        const lane = lanes(LANES);
        const queued = [];
        const screen = (name, ...args) => {
            screens += 1;
            queued.push(
                lane(() => audit(browser, ...args)).then(
                    (lines) => lines.map((line) => `${name}: ${line}`),
                    // Reported with the rest at the end, not as a crash half way.
                    (error) => [`${name}: could not be audited: ${error.message}`],
                ),
            );
        };
        for (const state of STATES)
            for (const tab of tabsOf(state))
                for (const [name, device] of [
                    ["desktop", DESKTOP],
                    ["phone", PHONE],
                ]) {
                    const url = `http://127.0.0.1:${demo.address().port}/index.html?state=${state}&tab=${tab}&frozen=1`;
                    screen(`${state}/${tab}/${name}`, url, device, "#overlay");
                }
        // The "My team" sheet, open, with the team list behind "Not my team?" too, on the
        // widest and the smallest screens.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ])
            for (const [view, steps] of [
                ["roster", 1],
                ["teams", 2],
            ]) {
                const url = `http://127.0.0.1:${demo.address().port}/index.html?state=waiting&tab=advice&frozen=1`;
                const open = async (page) => {
                    await page.getByRole("button", { name: /My team:/ }).click();
                    if (steps === 2)
                        await page.getByRole("button", { name: "Not my team?" }).click();
                    await page.waitForTimeout(100);
                };
                screen(`my team sheet (${view})/${name}`, url, device, "#overlay", null, open);
            }
        // The front page with its access key box open, and the draft page a returning person
        // (a key saved) gets.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const home = `http://127.0.0.1:${dashboard.address().port}/`;
            const openKey = async (page) => {
                await page.getByText("I have an access key").click();
                await page.getByLabel("Access key").waitFor();
            };
            screen(`dashboard front page, key box open ${name}`, home, device, null, null, openKey);
            screen(`dashboard / with a key saved ${name}`, home, device, null, savedKey);
        }
        // A sign-in card with its picture of the page (#2532), in both looks.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ])
            for (const colorScheme of ["light", "dark"]) {
                const url = `http://127.0.0.1:${dashboard.address().port}/touchdowns/`;
                const signedOut = (page) =>
                    page.route("**/auth/me", (route) =>
                        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
                    );
                const shown = (page) => page.locator(".ots-gate figure").waitFor();
                const looked = { ...device, colorScheme };
                screen(`gate ${name} ${colorScheme}`, url, looked, null, signedOut, shown);
            }
        // The NFL standings with a table of every club.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/standings/`;
            const answered = async (page) => {
                await answers(page);
                await noPictures(page);
            };
            const drawn = async (page) => {
                await page.getByRole("table", { name: "AFC East" }).waitFor();
            };
            screen(
                `dashboard /standings/ with a table ${name}`,
                url,
                device,
                null,
                answered,
                drawn,
            );
        }
        // The Draft page in March, with the road to the draft on it (#2706).
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const march = async (page) => {
                await page.clock.setFixedTime(new Date("2027-03-15T17:00:00Z"));
                await savedKey(page);
            };
            const act = (page) =>
                page.getByRole("heading", { name: "Road to the draft" }).waitFor();
            const url = `http://127.0.0.1:${dashboard.address().port}/`;
            screen(`dashboard / in March ${name}`, url, device, null, march, act);
        }
        // A club's off-season, and every club's free work (#2716).
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ])
            for (const [at, heading] of [
                ["#team/KC", "This off-season"],
                ["#free", "Free work"],
            ]) {
                const url = `http://127.0.0.1:${dashboard.address().port}/teams/${at}`;
                const open = async (page) => {
                    await answers(page);
                    await noPictures(page);
                    await savedKey(page);
                };
                const drawn = (page) => page.getByRole("heading", { name: heading }).waitFor();
                screen(`dashboard /teams/${at} ${name}`, url, device, null, open, drawn);
            }
        for (const path of checkedPages("a11y"))
            for (const [name, device] of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
            ]) {
                const url = `http://127.0.0.1:${dashboard.address().port}${path}`;
                screen(`dashboard ${path} ${name}`, url, device, null);
            }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/record/`;
            screen(
                `dashboard /record/ with a record ${name}`,
                url,
                device,
                null,
                lineupRecord.prepare,
                lineupRecord.act,
            );
        }
        // "Who should I start?" with its answer and three rows.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/start/?players=1.2.3`;
            const { prepare, act } = startShown;
            screen(`dashboard /start/ answered ${name}`, url, device, null, prepare, act);
        }
        // Who went where, with a day of moves.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/today/?view=moves`;
            const { prepare, act } = movesShown;
            screen(
                `dashboard /today/?view=moves answered ${name}`,
                url,
                device,
                null,
                prepare,
                act,
            );
        }
        // Depth charts, with a player who moved up.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/today/?view=depth`;
            const { prepare, act } = depthShown;
            screen(
                `dashboard /today/?view=depth answered ${name}`,
                url,
                device,
                null,
                prepare,
                act,
            );
        }
        // Player news with the days' changes, one of them on your team.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/today/`;
            const { prepare, act } = newsShown;
            screen(`dashboard /today/ answered ${name}`, url, device, null, prepare, act);
        }
        // Touchdown luck with both of its lists.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/touchdowns/`;
            const { prepare, act } = luckShown;
            screen(`dashboard /touchdowns/ answered ${name}`, url, device, null, prepare, act);
        }
        // A made cheat sheet, its own colors on the page's.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["tablet", { ...PHONE, viewport: { width: 820, height: 1180 } }],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/cheatsheet/`;
            const { prepare, act } = sheetShown;
            screen(`dashboard /cheatsheet/ made ${name}`, url, device, null, prepare, act);
        }
        // The waiver page with a league's moves, roster and trending players on it.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/`;
            const { prepare, act } = leagueShown;
            screen(`dashboard /league/ with advice ${name}`, url, device, null, prepare, act);
            screen(
                `dashboard /league/ trades ${name}`,
                url,
                device,
                null,
                tradesShown.prepare,
                tradesShown.act,
            );
        }
        // The early picks page with its list and movers.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/next-season/`;
            const { prepare, act } = earlyShown;
            screen(`dashboard /next-season/ ${name}`, url, device, null, prepare, act);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/steady/`;
            const { prepare, act } = steadyShown;
            screen(`dashboard /steady/ ${name}`, url, device, null, prepare, act);
        }
        // Who is it? with a wrong guess and then the right one.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/who-is-it/`;
            const { prepare, act } = puzzleSolved;
            screen(`dashboard /who-is-it/ solved ${name}`, url, device, null, prepare, act);
        }
        // Draft a past year: in the draft, in a week of the season, and at its end.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ])
            for (const [stage, act] of [
                ["draft", pastYearDraft],
                ["week", pastYearWeek],
                ["end", pastYearEnd],
            ]) {
                const url = `http://127.0.0.1:${dashboard.address().port}/past-year/`;
                screen(`/past-year/ ${stage} ${name}`, url, device, null, pastYearAnswers, act);
            }
        // The dynasty trade page with its chart and a checked trade.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/dynasty/`;
            const { prepare, act } = dynastyShown;
            screen(`dashboard /dynasty/ with a trade ${name}`, url, device, null, prepare, act);
            const moved = [moversShown.prepare, moversShown.act];
            screen(`dashboard /dynasty/ movers ${name}`, url, device, null, ...moved);
        }
        // The rankings page with its list, down to the narrowest phone.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["320px", { ...PHONE, viewport: { width: 320, height: 640 } }],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/rankings/`;
            const { prepare, act } = rankingsShown;
            const signedIn = async (page) => {
                await savedKey(page);
                await prepare(page);
            };
            screen(`dashboard /rankings/ ${name}`, url, device, null, signedIn, act);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["320px", { ...PHONE, viewport: { width: 320, height: 640 } }],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/how-long-out/`;
            const signedIn = async (page) => {
                await savedKey(page);
                await timeOutShown.prepare(page);
            };
            screen(
                `dashboard /how-long-out/ ${name}`,
                url,
                device,
                null,
                signedIn,
                timeOutShown.act,
            );
        }
        // The best seasons since 1999, with a list on it.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["320px", { ...PHONE, viewport: { width: 320, height: 640 } }],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/seasons/`;
            const prepare = (page) =>
                page.route("**/season-leaders?**", (route) =>
                    route.fulfill({
                        contentType: "application/json",
                        body: JSON.stringify(SEASONS),
                    }),
                );
            const act = (page) => page.getByRole("button", { name: "Alpha Back" }).waitFor();
            screen(`dashboard /seasons/ ${name}`, url, device, null, prepare, act);
        }
        // The draft rewind of one draft: summary, picks strip and the pick list.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/rewind/`;
            const { prepare, act } = rewindShown;
            screen(`dashboard /rewind/ with a draft ${name}`, url, device, null, prepare, act);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/rewind/`;
            const none = rewindNone;
            screen(
                `dashboard /rewind/ with no season ${name}`,
                url,
                device,
                null,
                none.prepare,
                none.act,
            );
            const open = strategiesOpen;
            const strategies = `http://127.0.0.1:${dashboard.address().port}/strategies/`;
            screen(
                `dashboard /strategies/ opened ${name}`,
                strategies,
                device,
                null,
                open.prepare,
                open.act,
            );
        }
        // The scouting page with every leaguemate's card and predicted picks.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/scouting/`;
            const { prepare, act } = scoutingShown;
            screen(`dashboard /scouting/ with a report ${name}`, url, device, null, prepare, act);
            for (const forecast of [true, false]) {
                const shown = scoutingNew(forecast);
                const what = forecast ? "a forecast" : "nothing";
                screen(
                    `dashboard /scouting/ new league, ${what} ${name}`,
                    url,
                    device,
                    null,
                    shown.prepare,
                    shown.act,
                );
            }
            const espn = scoutingEspnShown;
            screen(`dashboard /scouting/ ESPN ${name}`, url, device, null, espn.prepare, espn.act);
        }
        // The Rivalries tab with records, the closest games and the blowouts.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/`;
            const { prepare, act } = rivalriesShown;
            screen(`dashboard /league/ rivalries ${name}`, url, device, null, prepare, act);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/`;
            const { prepare, act } = injuryShown;
            screen(`dashboard /league/ injury luck ${name}`, url, device, null, prepare, act);
        }
        // Both lineups of the week, side by side.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/`;
            const { prepare, act } = bothShown;
            screen(`dashboard /league/ both lineups ${name}`, url, device, null, prepare, act);
            screen(
                `dashboard /league/ another game ${name}`,
                url,
                device,
                null,
                rivalShown.prepare,
                rivalShown.act,
            );
            screen(
                `dashboard /league/ just now ${name}`,
                url,
                device,
                null,
                justNowShown.prepare,
                justNowShown.act,
            );
        }
        // One NFL game open over the list, from its own address.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["320px", { ...SMALL_PHONE, viewport: { width: 320, height: 568 } }],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/#nfl-games/${lineupAdvice().week}/BUF`;
            const { prepare, act } = nflGameShown;
            screen(`dashboard /league/ one NFL game ${name}`, url, device, null, prepare, act);
        }
        // This week's preview.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/`;
            const { prepare, act } = previewShown;
            screen(`dashboard /league/ week preview ${name}`, url, device, null, prepare, act);
        }
        // Two of your own players compared.
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/league/`;
            const { prepare, act } = compareShown;
            for (const line of await audit(browser, url, device, null, prepare, act))
                problems.push(`dashboard /league/ compare two ${name}: ${line}`);
            screens += 1;
        }
        // The prep board: tiers (note editor open), bargains, movers and notes.
        for (const view of ["tiers", "editor", "league", "Bargains", "Movers", "My notes"])
            for (const [name, device] of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
            ]) {
                const url = `http://127.0.0.1:${dashboard.address().port}/board/`;
                const { prepare, act } = boardShown(view);
                screen(`dashboard /board/ ${view} ${name}`, url, device, null, prepare, act);
            }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/roles/`;
            const listed = (page) => page.getByText("Cal Moved").waitFor();
            screen(`dashboard /roles/ ${name}`, url, device, null, withRoles, listed);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/near-the-goal/`;
            const listed = (page) => page.getByText("Sam Sample").waitFor();
            const at = `dashboard /near-the-goal/ ${name}`;
            screen(at, url, device, null, withNearGoal, listed);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/offenses/`;
            const chosen = async (page) => {
                await page.getByRole("button", { name: "BUF" }).click();
                await page.getByText("Scores the most points a game.").waitFor();
            };
            const at = `dashboard /offenses/ ${name}`;
            screen(at, url, device, null, withOffenses, chosen);
        }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/with-without/?p=1`;
            const shown = (page) =>
                page
                    .getByRole("group", { name: "Teammate" })
                    .getByRole("button", { name: "Alex Example", exact: true })
                    .waitFor();
            const at = `dashboard /with-without/ ${name}`;
            screen(at, url, device, null, withSplits, shown);
        }
        // The account page: signed out, and signed in with what is kept and the delete form.
        for (const [state, prepare] of Object.entries(ACCOUNT_STATES))
            for (const [name, device] of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
            ]) {
                const url = `http://127.0.0.1:${dashboard.address().port}/account/`;
                screen(`dashboard /account/ ${state} ${name}`, url, device, null, prepare);
            }
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const url = `http://127.0.0.1:${dashboard.address().port}/account/#alert-messages`;
            const listed = (page) => page.getByText("Not delivered.").waitFor();
            screen(`dashboard /account/ messages ${name}`, url, device, null, withMessages, listed);
        }
        // The smallest common phone (360 px): nothing in the panel may stick out past its
        // right edge, where it is cut off and can't be scrolled to. On the report tab the
        // first team is opened too, since its lineup table only shows when opened (it
        // cut off "12th of 12" before the table was let to wrap).
        for (const state of STATES)
            for (const tab of tabsOf(state)) {
                const page = await browser.newPage(SMALL_PHONE);
                page.setDefaultTimeout(WAIT);
                try {
                    await page.goto(
                        `http://127.0.0.1:${demo.address().port}/index.html?state=${state}&tab=${tab}&frozen=1`,
                    );
                    await page.waitForTimeout(150);
                    if (tab === "report") {
                        await page.locator(".otc-report-row").first().click();
                        await page.locator(".otc-lineup").first().waitFor();
                    }
                    const out = await page.evaluate(() =>
                        [...document.querySelectorAll(".otc-body")]
                            .filter((body) => body.scrollWidth > body.clientWidth + 1)
                            .map(
                                (body) =>
                                    `the panel is ${body.scrollWidth} px wide in a ${body.clientWidth} px space`,
                            ),
                    );
                    for (const line of out) problems.push(`${state}/${tab}/360px: layout: ${line}`);
                } finally {
                    await page.close();
                }
                screens += 1;
            }
        // The finder, filled in: it passes the audit on the widest and the smallest
        // screens, nothing sticks out sideways down to 320 px, and the best pick stays
        // whole on screen over a laptop-sized window while a name is searched.
        for (const [state, tab, find] of FINDS)
            for (const [name, device] of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
            ]) {
                const url = `http://127.0.0.1:${demo.address().port}/index.html?state=${state}&tab=${tab}&${find}&frozen=1`;
                screen(`${state}/${tab}/${find}/${name}`, url, device, "#overlay");
            }
        for (const width of [320, 360, 400])
            for (const [state, tab, find] of FINDS) {
                const page = await browser.newPage({
                    viewport: { width, height: 780 },
                    hasTouch: true,
                    isMobile: true,
                });
                try {
                    await page.goto(
                        `http://127.0.0.1:${demo.address().port}/index.html?state=${state}&tab=${tab}&${find}&frozen=1`,
                    );
                    await page.locator(".otc-find-input").waitFor();
                    const wide = await page.evaluate(
                        () =>
                            [...document.querySelectorAll(".otc-body")].filter(
                                (body) => body.scrollWidth > body.clientWidth + 1,
                            ).length,
                    );
                    check(
                        wide === 0,
                        `${state}/${tab}/${find}: nothing sticks out sideways at ${width} px`,
                    );
                } finally {
                    await page.close();
                }
            }
        // A small phone, before your turn and on it: the plan or the best pick, and the
        // first row of the options after it, are on screen without scrolling (the
        // finder is a Find button until asked for, so it takes no room).
        for (const [state, extra] of [
            ["firstlook", "&chances=30,40,90"],
            ["mine", ""],
        ]) {
            const page = await browser.newPage({ viewport: { width: 390, height: 700 } });
            try {
                await page.goto(
                    `http://127.0.0.1:${demo.address().port}/index.html?state=${state}&tab=advice${extra}&frozen=1`,
                );
                await page.locator(".otc-find-open").waitFor();
                const seen = await page.evaluate(() => {
                    const body = document.querySelector(".otc-body").getBoundingClientRect();
                    const row = document.querySelector(
                        ".otc-table .otc-row, .otc-table [role=row]:nth-child(2)",
                    );
                    const top = row?.getBoundingClientRect().top ?? null;
                    return { bodyBottom: body.bottom, top };
                });
                check(
                    seen.top !== null && seen.top + 30 < seen.bodyBottom,
                    `${state}${extra}: the first option after the card shows at 390x700 (${JSON.stringify(seen)})`,
                );
            } finally {
                await page.close();
            }
        }
        {
            const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
            try {
                await page.goto(
                    `http://127.0.0.1:${demo.address().port}/index.html?state=mine&tab=advice&find=metcalf&frozen=1`,
                );
                const card = page.locator(".otc-best");
                await card.waitFor();
                const box = await card.boundingBox();
                check(
                    box !== null && box.y >= 0 && box.y + box.height <= 768,
                    `the best pick is whole on screen at 1366x768 while a name is searched (${JSON.stringify(box)})`,
                );
            } finally {
                await page.close();
            }
        }
        // A stale answer says so even when scrolled to the bottom: the "Updating" line
        // stays in view (it is the only cue; fading the rows failed contrast).
        for (const [name, device] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
        ]) {
            const page = await browser.newPage(device);
            await page.goto(
                `http://127.0.0.1:${demo.address().port}/index.html?state=stale&tab=advice&frozen=1`,
            );
            // On your own turn the card says it, and the line shows once that is scrolled away.
            await page.locator(".otc-updating").waitFor({ state: "attached" });
            const seen = await page.evaluate(async () => {
                const body = document.querySelector(".otc-body");
                const scrolls = body.scrollHeight > body.clientHeight + 100;
                body.scrollTop = body.scrollHeight;
                await new Promise((resolve) => globalThis.requestAnimationFrame(() => resolve()));
                const line = document.querySelector(".otc-updating").getBoundingClientRect();
                const box = body.getBoundingClientRect();
                const top = document.elementFromPoint(line.left + 40, line.top + line.height / 2);
                return {
                    scrolls,
                    inside: line.top >= box.top - 1 && line.bottom <= box.bottom + 1,
                    onTop: top?.closest(".otc-updating") !== null,
                };
            });
            check(
                seen.scrolls && seen.inside && seen.onTop,
                `${name}: the Updating line stays in view over scrolled stale advice (${JSON.stringify(seen)})`,
            );
            await page.close();
        }
        for (const lines of await Promise.all(queued)) problems.push(...lines);
        check(
            problems.length === 0,
            `${screens} screens pass WCAG 2.2 AA and the target sizes${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
    }
}

// Every check runs twice, with a dark device here and with a light one in a11y-light.e2e.mjs
// (the site follows the device), each in a job of its own.
main(process.env.OTC_COLOR_SCHEME === "light" ? "light" : "dark")
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
