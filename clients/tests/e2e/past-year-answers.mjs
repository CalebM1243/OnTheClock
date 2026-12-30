/** A made-up past year for the browser checks: the board, and the season of any draft. */
const PATTERN = ["RB", "WR", "WR", "RB", "TE", "WR", "RB", "QB"];
const players = Array.from({ length: 170 }, (_, i) => ({
    id: `00-${i}`,
    name: `Example Player ${i + 1}`,
    position: PATTERN[i % 8],
    club: i % 2 === 0 ? "OAK" : "KC",
    bye: 6,
    pick: i + 1.4,
    face: i % 5 === 0 ? null : String(4000 + i),
}));
const BOARD = {
    seed: "abcdef0123456789",
    year: 2019,
    scoring: "ppr",
    teams: 8,
    seat: 2,
    rounds: 13,
    players,
    room: players.map((_, i) => i),
};
const pick = (no) => ({
    no,
    round: no,
    seat: 2,
    player: `00-${no}`,
    name: `Example Player ${no}`,
    position: "RB",
    points: 210 - no,
    games: 12,
    draftedAs: no,
    finished: no === 4 ? null : no + 7,
});
const week = (number, playoffs, games) => ({
    week: number,
    playoffs,
    lineup: ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX"].map((slot, i) => ({
        slot,
        player: i === 0 ? null : `00-${i}`,
        points: i * 3.1,
    })),
    table: [2, 1, 3, 4, 5, 6, 7, 8].map((seat) => ({
        seat,
        wins: 9 - seat,
        losses: seat,
        ties: 0,
        points: 1500 - seat,
    })),
    games: games.map(([home, away]) => ({
        home,
        away,
        homePoints: 111.4,
        awayPoints: 98.2,
        winner: home,
    })),
});
const EVERY = [
    [2, 1],
    [3, 4],
    [5, 6],
    [7, 8],
];
const SEASON = {
    year: 2019,
    champion: 3,
    place: 2,
    order: [3, 2, 1, 4, 5, 6, 7, 8],
    team: Array.from({ length: 13 }, (_, i) => pick(i + 1)),
    best: pick(9),
    worst: pick(4),
    passedOn: { mine: pick(3), man: { ...pick(5), seat: 5 } },
    weeks: [
        ...Array.from({ length: 13 }, (_, i) => week(i + 1, false, EVERY)),
        week(14, true, [
            [2, 4],
            [3, 1],
        ]),
        week(15, true, [[3, 2]]),
    ],
};

/** Answers the page's three reads. */
export const pastYearAnswers = (page) =>
    page.route("**/api/v1/past-year**", (route) => {
        const { pathname } = new URL(route.request().url());
        const body = pathname.endsWith("/season")
            ? SEASON
            : pathname.endsWith("/drafts")
              ? { drafts: [] }
              : BOARD;
        return route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
    });

const button = (page, name) => page.getByRole("button", { name, exact: true });

/** The draft under way, with a player's row opened. */
export async function pastYearDraft(page) {
    await button(page, "Start the draft").click();
    await page.locator(".otpy-list .ot-btn").first().click();
    await page.locator(".otpy-who").first().click();
}

/** A week of the season, then its end. */
export async function pastYearWeek(page) {
    await button(page, "Start the draft").click();
    for (let i = 0; i < 13; i++) await page.locator(".otpy-list .ot-btn").first().click();
    await button(page, "Play the season").click();
    await page.getByRole("heading", { name: "Week 1", exact: true }).waitFor();
}

export async function pastYearEnd(page) {
    await pastYearWeek(page);
    await button(page, "Show me the end").click();
    await page.getByRole("heading", { name: "You came 2nd of 8" }).waitFor();
}
