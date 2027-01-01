// Made-up answers for single pages, used by a11y.e2e.mjs and more-screens.e2e.mjs.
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
const json = (body) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
});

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

/** A browser that has a key saved, as a returning person's does: the draft page, not the front page. */
const savedKey = (page) =>
    page.addInitScript(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "e2e-token-0123456789", draftId: null, slots: {} }),
        ),
    );

export {
    SPLIT_SIDE,
    SPLIT_MAN,
    SPLIT,
    MATE,
    withSplits,
    json,
    lineupRecord,
    steadyShown,
    move,
    movesShown,
    depthShown,
    news,
    newsShown,
    savedKey,
};
