// The pages that screens.mjs leaves out, each with made-up answers, for more-screens.e2e.mjs.
// `saved` asks for a saved league and key, `before` puts answers in place, `act` gets to the
// screen, and `shows` is on the page only once the answers have drawn.
import { rememberFirst } from "./league-answers.mjs";
import * as fixtures from "./page-fixtures.mjs";
import { pastYearAnswers, pastYearDraft, pastYearEnd, pastYearWeek } from "./past-year-answers.mjs";
import { answers } from "./screens.mjs";
import { answer as tryAnswer } from "./try-fixture.mjs";

const json = (route, body) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });

const answering = (address, body) => (page) => page.route(address, (route) => json(route, body));

const NAMES = ["Bartholomew Longfellow-Winterbottom", "Ab Ox", "Cal Dune", "Eli Marsh"];
const many = (count, make) => Array.from({ length: count }, (_, i) => make(i));
const named = (i) => NAMES[i] ?? `Player ${i + 1}`;
const position = (i) => ["QB", "RB", "WR", "TE"][i % 4];

const AGES = {
    season: 2027,
    first: 1999,
    last: 2025,
    withoutBirthDate: 0,
    positions: ["QB", "RB", "WR", "TE"].map((spot) => ({
        position: spot,
        bars: [24, 25, 26, 27].map((age) => ({ age, top12: 2, top24: 4, again: 11, of: 20 })),
        oldest: [
            {
                playerId: "1",
                name: NAMES[0],
                team: "KC",
                year: 2020,
                age: 36,
                rank: 3,
                again: true,
            },
        ],
        youngest: [],
    })),
};

const DRAFT_CLASS = {
    year: 2026,
    years: [2026, 2025],
    players: many(8, (i) => ({
        name: named(i),
        position: position(i),
        college: "State",
        height: 76,
        weight: 220,
        round: 1,
        pick: i + 1,
        club: "KC",
        tests: [{ test: "forty", value: 4.5 + i / 100, betterThan: 84 }],
        alike: [],
        teammates: [],
        teammateIds: [],
        sleeperId: null,
    })),
};

const STATS = {
    season: 2026,
    firstSeason: 1999,
    lastSeason: 2026,
    source: "weeks",
    latestWeek: 16,
    firstWeek: 1,
    endWeek: 16,
    per: "total",
    hidden: 0,
    closed: null,
    players: many(12, (i) => ({
        playerId: `${i + 1}`,
        name: named(i),
        position: position(i),
        team: "KC",
        clubs: [],
        games: 10,
        points: 200 - i,
        completions: null,
        attempts: null,
        passYards: null,
        passTouchdowns: null,
        interceptions: null,
        carries: 40 + i,
        rushYards: 200,
        rushTouchdowns: 1,
        targets: 20,
        catches: 12,
        recYards: 110,
        recTouchdowns: 0,
        snaps: null,
        nearGoal: null,
    })),
};

const TRADE_CHART = {
    week: 13,
    weeksCounted: 4,
    late: true,
    projectionsAt: null,
    players: many(12, (i) => ({
        playerId: `${i + 1}`,
        name: named(i),
        position: position(i),
        team: "KC",
        injury: null,
        value: 100 - i * 4,
        change: i % 3 === 0 ? null : 5,
        mine: i === 1,
    })),
};

const adds = (from, count) =>
    many(count, (i) => ({
        playerId: `${from + i}`,
        name: named(i),
        position: position(i),
        team: "KC",
        injury: null,
        count: 900 - i,
        share: 40,
        opponent: "@ BUF",
        fact: i === 0 ? "Somebody Longname is on injured reserve" : null,
    }));
const TRENDING = { hours: 24, week: 9, added: adds(0, 10), dropped: adds(40, 4) };

const both =
    (...befores) =>
    async (page) => {
        for (const before of befores) await before(page);
    };

const trending = answering("**/api/v1/trending", TRENDING);
const tryPack = async (page) => {
    await page.route("**/auth/me", (route) =>
        json(route, { signedIn: false, google: true, features: ["try_draft"] }),
    );
    await page.route("**/api/v1/try**", (route) =>
        json(route, tryAnswer(new URL(route.request().url()).pathname)),
    );
};

const screen = (path, extra = {}) => ({ name: path, path: `/app${path}`, ...extra });
const text = (words) => (page) => page.getByText(words).first().waitFor();

export const MORE_SCREENS = [
    screen("/ages/", {
        before: answering("**/api/v1/ages?**", AGES),
        // A phone shows one position at a time, and not the first.
        act: (page) => page.locator(".otag-chart:visible").first().waitFor(),
    }),
    screen("/all/"),
    screen("/draft-class/", {
        before: answering("**/api/v1/draft-class**", DRAFT_CLASS),
        shows: NAMES[0],
    }),
    screen("/extension/"),
    screen("/grade/"),
    screen("/guillotine/"),
    screen("/handcuffs/"),
    screen("/host/"),
    screen("/how-long-out/", { saved: true }),
    screen("/near-the-goal/"),
    screen("/nfl-playoffs/"),
    screen("/offenses/", { act: (page) => page.getByRole("button", { name: "BUF" }).click() }),
    screen("/past-year/", { before: pastYearAnswers }),
    ...Object.entries({ draft: pastYearDraft, week: pastYearWeek, end: pastYearEnd }).map(
        ([stage, act]) => ({
            ...screen("/past-year/", { before: pastYearAnswers, act }),
            name: `/past-year/, ${stage}`,
        }),
    ),
    screen("/player-stats/", {
        before: answering("**/api/v1/stats/players?**", STATS),
        shows: NAMES[0],
    }),
    screen("/playoff-pool/"),
    screen("/problem/"),
    screen("/rankings/", { saved: true }),
    screen("/record/", {
        before: fixtures.lineupRecord.prepare,
        act: fixtures.lineupRecord.act,
    }),
    screen("/rounds/"),
    screen("/sample/"),
    screen("/steady/", {
        before: fixtures.steadyShown.prepare,
        act: fixtures.steadyShown.act,
    }),
    screen("/this-or-that/", { saved: true }),
    screen("/today/", {
        before: both(fixtures.newsShown.prepare, trending),
        act: text("Headlines"),
    }),
    screen("/today/?view=moves", {
        before: fixtures.movesShown.prepare,
        act: fixtures.movesShown.act,
    }),
    screen("/today/?view=depth", {
        before: fixtures.depthShown.prepare,
        act: fixtures.depthShown.act,
    }),
    screen("/trade-chart/", {
        before: answering("**/api/v1/trade-chart?**", TRADE_CHART),
        shows: NAMES[0],
    }),
    screen("/trending/", { before: trending, shows: NAMES[0] }),
    screen("/try/", { before: tryPack }),
    screen("/who-is-it/"),
    screen("/with-without/?p=1", { before: fixtures.withSplits }),
    screen("/yearbook/", { saved: true }),
];

/** Opens one of them; `base`: the dashboard's address. */
export async function openMore(page, base, { path, saved, before, act, shows }, options) {
    await answers(page);
    if (saved) {
        await rememberFirst(page);
        await fixtures.savedKey(page);
    }
    await before?.(page);
    await page.goto(`${base}${path}`, options);
    await act?.(page);
    if (shows !== undefined) await page.getByText(shows).first().waitFor();
}
