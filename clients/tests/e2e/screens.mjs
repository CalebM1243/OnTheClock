// The screens people use, with made-up answers, for the checks that walk all of them
// (every-screen.e2e.mjs, focus-sweep.e2e.mjs). A new page needs one line in SCREENS, or in
// more-answers.mjs, whose pages more-screens.e2e.mjs walks the same way.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { answerAll, json, rememberFirst } from "./league-answers.mjs";
import { HINDSIGHT_PATH, NEWER } from "./newer-answers.mjs";
import { NEW_SCREENS } from "./new-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
export const TOKEN = "k".repeat(24);
export const BOARD = {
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
    players: Array.from({ length: 16 }, (_, i) => ({
        playerId: `sleeper:${i + 1}`,
        name: `Player ${i + 1}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        points: 300 - i,
        value: 120 - i * 3,
        valueRank: i + 1,
        overallTier: Math.ceil((i + 1) / 4),
        positionTier: 1,
        adp: i + 1,
        adpGap: i === 1 ? 20 : 0,
        label: i === 1 ? "sleeper" : null,
        adpChange: i === 1 ? 6 : null,
        injury: null,
    })),
};
export const ACCOUNT = {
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
    kept: [{ what: "ESPN leagues read for waiver advice", count: 2 }],
};
export const DYNASTY = {
    format: "1qb",
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "ppr startups 2021-2024",
    players: Array.from({ length: 12 }, (_, i) => ({
        playerId: `p${i}`,
        name: `Player Number ${i}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        place: i + 1,
        value: 300 - i * 20,
    })),
    picks: [{ round: 1, slot: null, value: 100 }],
    margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
    evenLead: 0.1,
};
/** A made-up club. */
const NFL_TEAM = {
    team: "KC",
    positions: ["QB", "RB", "WR", "TE", "K"].map((position) => ({
        position,
        players: [1, 2, 3].map((place) => ({
            playerId: `${position}${place}`,
            name: `${position} Player ${place}`,
            place,
            injury: place === 1 ? "Out" : null,
            bodyPart: place === 1 ? "Knee" : null,
            nextUp: place === 2,
            espnId: null,
            yahooId: null,
        })),
    })),
    defenseId: "KC",
    games: [{ week: 16, opponent: "SF", home: false, kickoff: "2099-12-27T18:00:00Z" }],
    bye: 6,
    readAt: "2026-12-27T12:00:00Z",
    // The club's off-season (#2716), made up.
    offSeason: {
        season: 2026,
        inSeason: false,
        targetsFree: 0.38,
        carriesFree: 0.12,
        gone: [
            {
                playerId: "gone1",
                name: "Gone Receiver With A Long Name",
                position: "WR",
                other: "SF",
                targetShare: 0.3,
                carryShare: 0,
            },
            {
                playerId: "gone2",
                name: "Gone Back",
                position: "RB",
                other: null,
                targetShare: 0.08,
                carryShare: 0.12,
            },
        ],
        new: [
            {
                playerId: "new1",
                name: "New Tight End",
                position: "TE",
                other: "NE",
                targetShare: 0.14,
                carryShare: 0,
            },
        ],
        rookies: [{ name: "New Rookie", position: "WR", round: 1, pick: 20, playerId: null }],
    },
};

/** Every club's free work, made up. */
const OPEN_WORK = {
    season: 2026,
    inSeason: false,
    clubs: ["KC", "LAR", "SF"].map((team, i) => ({
        team,
        targetsFree: 0.1 * (i + 1),
        carriesFree: 0.4 - 0.1 * i,
        gone: NFL_TEAM.offSeason.gone[0],
        new: NFL_TEAM.offSeason.new[0],
    })),
};
export const scoreboard = readFileSync(
    join(root, "../backend/src/ontheclock/showcase/scoreboard.json"),
    "utf8",
);

/** A made-up season of two clubs and a bye. */
const CHANCES = {
    season: 2026,
    status: "open",
    week: 16,
    clubs: [
        ["BUF", "MIA"],
        ["MIA", "BUF"],
        ["DET", "GB"],
        ["GB", "DET"],
    ].map(([team, other], i) => ({
        team,
        weeks: [15, 16, 18].map((week) => ({
            week,
            opponent: other,
            home: i % 2 === 0,
            neutral: false,
            chance: i % 2 === 0 ? 0.83 : 0.17,
            lined: week === 16,
            won: week < 16 ? i % 2 === 0 : null,
        })),
    })),
};

/** A made-up table: every club, part way through a season. */
const DIVISION_CLUBS = [
    "BUF MIA NE NYJ",
    "BAL CIN CLE PIT",
    "HOU IND JAX TEN",
    "DEN KC LAC LV",
    "DAL NYG PHI WAS",
    "CHI DET GB MIN",
    "ATL CAR NO TB",
    "ARI LAR SEA SF",
];
const recordOf = (wins, losses, ties = 0) => ({
    wins,
    losses,
    ties,
    percent: (wins + ties / 2) / Math.max(1, wins + losses + ties),
});
const NFL_STANDINGS = {
    season: 2026,
    final: false,
    behind: false,
    clubs: DIVISION_CLUBS.flatMap((teams, d) =>
        teams.split(" ").map((team, place) => ({
            team,
            conference: d < 4 ? "AFC" : "NFC",
            division: ["East", "North", "South", "West"][d % 4],
            record: recordOf(11 - place * 2, 4 + place * 2),
            home: recordOf(6 - place, 2 + place),
            away: recordOf(5 - place, 2 + place),
            inDivision: recordOf(4 - place, 1 + place),
            inConference: recordOf(8 - place, 3 + place),
            pointsFor: 401 - place * 33,
            pointsAgainst: 280 + place * 29,
            last: ["W", "L", "W", "W", "L"],
            run: "L1",
            playing: d === 0 && place < 2,
            next: { week: 17, opponent: "KC", home: place % 2 === 0, kickoff: null },
            place: place + 1,
            level: false,
            conferencePlace: place * 4 + 1,
            conferenceLevel: true,
        })),
    ),
};
/** A week recap someone sent as a link, with the longest names a league gives. */
export const SHARED = {
    season: 2027,
    week: 14,
    playoff: true,
    leagueName: "The Thursday Night Dynasty League of Extraordinary Managers",
    headline: "Supercalifragilisticexpialidocious Team edged the Sunday Best by half a point",
    lead: null,
    games: [
        {
            headline: "Supercalifragilisticexpialidocious Team edged it",
            text: "It was decided on Monday night, by the last player to take the field.",
            first: "Supercalifragilisticexpialidocious Team",
            second: "Sunday Best",
            firstPoints: 141.5,
            secondPoints: 141,
        },
    ],
    awards: ["High score: Supercalifragilisticexpialidocious Team, 141.5 points."],
    table: ["Supercalifragilisticexpialidocious Team", "Sunday Best"].map((name, i) => ({
        name,
        rank: i + 1,
        previousRank: 2 - i,
        record: { wins: 10 - i, losses: 3 + i, ties: 0 },
    })),
};

/** A made-up week of the NFL's best, with a long name in it. */
const leader = (id, name, position, points, status) => ({
    playerId: id,
    name,
    position,
    team: "KC",
    opponent: "DEN",
    points,
    line: "312 yards, 3 touchdowns",
    status,
    owner: status === "taken" ? "The Extraordinarily Long Team Name" : null,
});
const PASSER = leader("1", "Alexandrina Featherstonehaugh-Montgomery", "QB", 31.4, "taken");
const RUNNER = leader("2", "Bo Back", "RB", 28.1, "free");
const LEADERS = {
    unread: false,
    season: 2026,
    week: 16,
    latest: 16,
    soFar: false,
    positions: [
        { position: "QB", players: [PASSER] },
        { position: "RB", players: [RUNNER] },
    ],
    best: [
        { slot: "QB", player: PASSER },
        { slot: "RB", player: RUNNER },
        { slot: "K", player: null },
    ],
    total: 59.5,
    yours: 41.2,
};

/** Every club plays the next one, every week but one. */
const CLUB_CODES = ["BUF", "MIA", "NE", "NYJ", "KC", "DEN", "LV", "LAC"];
export const NFL_SCHEDULE = {
    season: 2026,
    week: 16,
    clubs: CLUB_CODES.map((team, i) => ({
        team,
        weeks: Array.from({ length: 18 }, (_, w) =>
            w === 6 ? null : { opponent: CLUB_CODES[i ^ 1], home: i % 2 === 0, neutral: w === 3 },
        ),
    })),
};

/** The players' and teams' pictures come from two servers: nothing here goes to them. */
export const noPictures = (page) =>
    page.route(/^https:\/\/(sleepercdn\.com|a\.espncdn\.com)\//, (route) => route.abort());

/** Made-up seasons for the best seasons page: a long name, and a place that is unknown. */
export const SEASONS = {
    first: 1999,
    last: 2025,
    season: 2025,
    withoutBonuses: true,
    closed: null,
    rows: ["Alpha Back", "Bartholomew Featheringstonehaugh-Worthington", "Cy"].map((name, i) => ({
        rank: i === 2 ? null : i + 1,
        playerId: `00-000000${i + 1}`,
        name,
        position: "RB",
        team: "SD",
        year: 2006,
        games: 16,
        points: 481.1 - 40 * i,
        perGame: 30.1 - 2 * i,
        line: "348 car, 1815 yds, 28 TD · 56 rec, 508 yds, 3 TD",
    })),
};

/** The pages' own server calls, answered: the League pages' answers, and these on top. */
/** A made-up season's steals, busts and undrafted players. */
export const SEASON_VALUES = {
    season: "2026",
    weeks: 17,
    teams: 12,
    readOn: "2027-01-05",
    players: ["Amari Stonebridge", "Devin Okonkwo-Baptiste", "Bo Kettering", "Cal Marsh"].map(
        (name, i) => ({
            playerId: `sleeper:${i + 1}`,
            name,
            position: ["RB", "WR", "QB", "DEF"][i],
            team: "KC",
            pick: i === 3 ? null : 12 * i + 2,
            round: i === 3 ? null : i + 1,
            pickedRank: i === 3 ? null : i + 1,
            finishedRank: i + 1,
            points: 250 - 30 * i,
            gave: 140 - 20 * i,
            over: [118, -64, 41, 27][i],
            missed: i === 1 ? 9 : 0,
        }),
    ),
};

/** Who is it? with made-up players; the first is the day's answer. */
const PUZZLE_PLAYERS = ["Ada Example-Longname", "Bo Sample"].map((name, i) => ({
    playerId: `00-000000${i}`,
    name,
    position: i === 0 ? "RB" : "WR",
    clubs: ["KC"],
    years: [2019, 2020],
    best: 250 - i * 40,
}));
export const PUZZLE = {
    day: 400,
    today: 400,
    date: "2027-02-04",
    players: PUZZLE_PLAYERS,
    answer: {
        ...PUZZLE_PLAYERS[0],
        line: "300 carries, 1,500 yards, 14 touchdowns",
        bestYear: 2019,
        bestClub: "KC",
        seasons: [
            { year: 2019, points: 250 },
            { year: 2020, points: 180 },
        ],
        top: 2,
    },
};

export async function answers(page) {
    await answerAll(page, false);
    await noPictures(page);
    for (const [address, body] of NEWER) await page.route(address, (route) => json(route, body));
    await page.route("**/api/v1/recaps/demo", (route) => json(route, SHARED));
    await page.route("**/api/v1/board?**", (route) => json(route, BOARD));
    await page.route("**/api/v1/season-values?**", (route) => json(route, SEASON_VALUES));
    await page.route("**/api/v1/board/notes", (route) => json(route, []));
    await page.route("**/api/v1/win-chances", (route) => json(route, CHANCES));
    await page.route("**/api/v1/week-leaders?**", (route) => json(route, LEADERS));
    await page.route("**/api/v1/account", (route) => json(route, ACCOUNT));
    await page.route("**/api/v1/dynasty/**", (route) => json(route, DYNASTY));
    await page.route("**/season-leaders?**", (route) => json(route, SEASONS));
    await page.route("**/api/v1/puzzle**", (route) => json(route, PUZZLE));
    await page.route("**/api/v1/nfl/standings", (route) => json(route, NFL_STANDINGS));
    await page.route("**/api/v1/rewind", (route) => json(route, ["2025"]));
    await page.route("**/api/v1/picks", (route) => json(route, PICKS));
    await page.route("**/api/v1/picks/**", (route) => json(route, PICKS));
    await page.route("**/api/v1/nfl/teams/**", (route) => json(route, NFL_TEAM));
    await page.route("**/api/v1/nfl/open-work", (route) => json(route, OPEN_WORK));
    await page.route("**/api/v1/nfl/schedule", (route) => json(route, NFL_SCHEDULE));
    await page.route("**/api/v1/stats", (route) =>
        route.fulfill({ contentType: "application/json", body: scoreboard }),
    );
}

const pickGame = (away, home, over) => ({
    id: `${away}@${home}`,
    away,
    home,
    kickoff: "2027-09-12T17:00:00Z",
    state: "before",
    open: true,
    favorite: home,
    by: 3.5,
    awayScore: null,
    homeScore: null,
    awayRecord: "1-0",
    homeRecord: "0-1",
    winner: null,
    pick: null,
    sure: false,
    ...over,
});
const tally = { right: 9, of: 16, points: 10, favoriteRight: 8 };
/** A week of made-up picks: one finished, one picked, one open. */
const PICKS = {
    season: 2027,
    week: 2,
    weeks: [1, 2, 3],
    games: [
        pickGame("KC", "BUF", {
            state: "over",
            open: false,
            winner: "KC",
            pick: "BUF",
            sure: true,
            awayScore: 27,
            homeScore: 20,
        }),
        pickGame("DAL", "NYG", { pick: "DAL" }),
        pickGame("SF", "SEA", {}),
    ],
    thisWeek: { right: 0, of: 1, points: 0, favoriteRight: 0 },
    seasonTally: tally,
    longestRun: 5,
    now: "2027-09-12T18:00:00Z",
};

/** The League page's pages: its buttons, and the ones behind More. */
const TABS = [
    ["This week", null],
    ["Waivers", null],
    ["Lineup", "Best lineup"],
    ["Trades", null],
    ["More", null],
    ["Standings", null],
    ["Week by week", null],
    ["All rosters", null],
    ["Weeks ahead", null],
    ["Playoff odds", null],
    ["Power rankings", null],
    ["League rules", null],
    ["Luck", null],
    ["Rivalries", null],
    ["Trades and pickups", "League leaderboard"],
    ["What if", null],
    ["Lineup regret", "Points left on the bench"],
    ["Season recap", null],
    ["Week recap", "Awards"],
    ["Managers", null],
    ["Draft vs reality", null],
];

export async function openTab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    if (label !== "More") await page.getByRole("button", { name: label, exact: true }).click();
}

/** Choices that show only once something is pressed: pressed here, so they are looked at. */
const PRESS = {
    "Weeks ahead": (page) => page.locator(".otl-wk-press").first().click(),
    Lineup: async (page) => {
        const fold = page.locator("details.otl-any");
        await fold.locator("summary").click();
        await fold.locator(".otl-any-faces button").first().click();
    },
    "Playoff odds": (page) => page.locator(".otl-legend button").first().click(),
    Luck: (page) => page.locator(".otl-luckpick button").first().click(),
};

const leagueTab = ([label, heading]) => ({
    name: `League, ${label}`,
    path: "/app/league/",
    saved: true,
    async act(page) {
        await openTab(page, label);
        if (heading !== null) await page.getByRole("heading", { name: heading }).first().waitFor();
        await PRESS[label]?.(page);
    },
});

/** new-screens.mjs's screens, as this list wants them. */
const newScreen = ({ name, path, saved, before, act }) => ({
    name,
    path: `/app${path}`,
    saved: saved === true || path === "/league/",
    before,
    act,
});

/** Opens a screen of the list: what it needs saved and answered first, then the page, then the
 * way to the screen. `bases`: the addresses of the panel's demo and of the dashboard. */
export async function openScreen(page, bases, screen, options) {
    await answers(page);
    if (screen.saved) await rememberFirst(page);
    await screen.before?.(page);
    await page.goto(`${screen.panel ? bases.demo : bases.dashboard}${screen.path}`, options);
    await screen.act?.(page);
}

export const SCREENS = [
    ...NEW_SCREENS.map(newScreen),
    ...[
        "board",
        "rookies",
        "practice",
        "dynasty",
        "milestones",
        "keepers",
        "picks",
        "start",
        "touchdowns",
        "moves",
        "depth-watch",
        "cheatsheet",
        "season-values",
        "scouting",
        "survivor",
        "leaders",
        "teams",
        "schedule",
        "scoring",
        "corrections",
        "streamers",
        "roles",
        "outlook",
        "career",
        "standings",
        "stats",
        "strategies",
        "team-names",
        "rewind",
        "seasons",
        "draft-order",
        "season",
        "account",
        "away",
        "monday",
        "new",
        "next-season",
        "guide",
        "privacy",
        "terms",
    ].map((page) => ({ name: page, path: `/app/${page}/` })),
    { name: "front page", path: "/app/" },
    { name: "best possible draft", path: HINDSIGHT_PATH },
    { name: "shared recap", path: "/app/recap/?id=demo" },
    // Either name of a view: PR 1956 shortens the first two.
    ...[/^Bargains( & overpriced)?$/, /^(Movers|Moving up & down)$/, /^My list$/].map((view) => ({
        name: `board, ${view.source}`,
        path: "/app/board/",
        act: (page) => page.getByRole("button", { name: view }).click(),
    })),
    {
        name: "sunday plan",
        path: "/app/sunday-plan/",
        saved: true,
        act: async (page) => {
            await page.getByText(/^Counted \d+ of \d+ leagues\.$/).waitFor();
        },
    },
    {
        name: "dynasty, check a trade",
        path: "/app/dynasty/",
        act: (page) => page.getByRole("button", { name: "Check a trade" }).click(),
    },
    ...TABS.map(leagueTab),
    // The panel is no page of its own, so it has no h1 to count.
    ...["advice", "odds", "opponents"].map((tab) => ({
        name: `draft panel, ${tab}`,
        path: `/index.html?state=mine&tab=${tab}&frozen=1`,
        panel: true,
    })),
];
