// The pages that came with 27 December 2026, which the walking checks did not open yet:
// All players, Your players, the drawn playoff bracket, the dynasty movers, the player view
// opened from a name, and "Share my season". screens.mjs and phone-screens.mjs both walk
// these. `before` puts answers in place before the page opens, `saved` asks for a saved league; `act` gets to the screen.
import * as made from "./league-fixture.mjs";

const json = (route, body) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });

const answer = (address, body) => (page) =>
    page.route(address, (route) => json(route, body(new URL(route.request().url()))));

const WAIT = { timeout: 15_000 };
const button = (page, name) => page.getByRole("button", { name, exact: true }).first();

/** A tab of the League page, behind More or not. */
async function tab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await button(page, label).click();
}

export const NEW_SCREENS = [
    {
        name: "All players",
        path: "/league/",
        before: answer(/\/leagues\/\d+\/players\?/, (url) =>
            made.playerList(Number(url.searchParams.get("page") ?? 1)),
        ),
        async act(page) {
            await tab(page, "Waivers");
            await button(page, "All players").click();
            await page.locator(".otl-all tbody tr").first().waitFor(WAIT);
        },
    },
    {
        name: "All players, Use",
        path: "/league/",
        before: answer(/\/leagues\/\d+\/players\?/, (url) =>
            made.playerList(Number(url.searchParams.get("page") ?? 1)),
        ),
        async act(page) {
            await tab(page, "Waivers");
            await button(page, "All players").click();
            // From 1100 px there is one full table, with how each is used in it, and no menu.
            if (page.viewportSize().width >= 1100) {
                await page.locator(".otl-all tbody tr").first().waitFor(WAIT);
                return;
            }
            await page.getByLabel("Show").selectOption("use");
            await page.locator(".otl-all-use tbody tr").first().waitFor(WAIT);
        },
    },
    {
        name: "Your players",
        path: "/league/",
        // Two leagues are said to be saved, so the League page opens on the list of them. Said
        // to this page only: the phone checks share one storage between their screens.
        async before(page) {
            await page.route("**/api/v1/sleeper/users/**", (route) =>
                json(
                    route,
                    ["Office League", "Family League"].map((name, i) => ({
                        leagueId: `118020837153135001${6 + i}`,
                        name,
                        teams: 12,
                        guillotine: false,
                        status: "in_season",
                    })),
                ),
            );
            await page.route(/\/api\/v1\/(practice\/)?espn(-|\/)leagues$/, (route) =>
                json(route, []),
            );
            await page.addInitScript(() => {
                const count = "ontheclock.league.count.v1";
                const { prototype } = globalThis.Storage;
                const { getItem, setItem } = prototype;
                prototype.getItem = function (key) {
                    return key === count
                        ? JSON.stringify({ n: 2, at: Date.now() })
                        : getItem.call(this, key);
                };
                prototype.setItem = function (key, value) {
                    if (key !== count) setItem.call(this, key, value);
                };
            });
        },
        async act(page) {
            await button(page, "Your players").click();
            await page.getByText(/^Counted \d of \d leagues$/).waitFor(WAIT);
            await page.locator(".olp-row summary").first().click();
        },
    },
    {
        name: "playoff bracket",
        path: "/league/",
        before: answer("**/playoff-odds**", () => made.playoffOddsInPlayoffs()),
        async act(page) {
            await tab(page, "Playoff odds");
            await page.locator(".otl-br-game").first().waitFor(WAIT);
        },
    },
    {
        name: "dynasty movers",
        path: "/dynasty/",
        before: answer("**/api/v1/dynasty/**", (url) =>
            url.pathname.includes("/history") ? made.valueLine() : made.dynastyMovers(),
        ),
        async act(page) {
            await button(page, "Movers").click();
            await page
                .getByRole("button", { name: /^Line for / })
                .first()
                .click();
            await page.locator(".otdy-spark").waitFor(WAIT);
        },
    },
    {
        name: "player view",
        path: "/league/",
        before: answer("**/players/**", () => made.playerView()),
        async act(page) {
            await tab(page, "Lineup");
            await page.locator("button.ot-tap:not([data-team])").first().click();
            await page.getByRole("dialog").getByRole("heading").first().waitFor(WAIT);
        },
    },
    {
        name: "Share my season",
        path: "/league/",
        before: answer("**/transactions**", () => ({ ...made.transactionsCard(), mine: 1 })),
        async act(page) {
            await tab(page, "Season recap");
            await button(page, "Share my season").click();
            await page.getByRole("dialog").locator("img, canvas").first().waitFor(WAIT);
        },
    },
];

/** The playoffs once your team has won them: the season's cards open after that. */
const won = () => {
    const odds = made.playoffOddsInPlayoffs();
    const mine = odds.mine ?? 1;
    const teams = odds.bracket.teams.map((row) =>
        row.team === mine ? { ...row, state: "champion", outRound: null } : row,
    );
    return { ...odds, mine, bracket: { ...odds.bracket, teams } };
};

NEW_SCREENS.push(
    {
        name: "Season recap, season over",
        path: "/league/",
        before: answer(/\/playoff-odds/, won),
        async act(page) {
            await tab(page, "Season recap");
            await page.getByRole("region", { name: "More of this season" }).waitFor(WAIT);
        },
    },
    {
        name: "Your season, the cards",
        path: "/season/",
        before: answer(/\/playoff-odds/, won),
        // Both pages are empty without a saved league, and read it as they open.
        saved: true,
        async act(page) {
            await page.getByRole("button", { name: /next/i }).first().waitFor(WAIT);
        },
    },
    {
        name: "Sunday on the TV",
        path: "/sunday/",
        saved: true,
        async act(page) {
            await page.locator(".osu-card").first().waitFor(WAIT);
        },
    },
);

NEW_SCREENS.push({
    name: "Practice report",
    path: "/injuries/",
    before: answer("**/api/v1/injuries", () => ({
        season: 2026,
        week: 17,
        published: "2027-01-01T07:01:00Z",
        games: [
            {
                away: "DEN",
                home: "KC",
                kickoff: "2027-01-03T18:00:00Z",
                days: ["2026-12-30", "2026-12-31", "2027-01-01"],
                players: ["none", "resting"].map((mark, i) => ({
                    playerId: `made-up-${i}`,
                    name: "A Made Up Player With A Long Name",
                    team: "KC",
                    position: "RB",
                    injury: "Hamstring",
                    practice: [mark, "limited", "later"],
                    status: "Questionable",
                    tag: "Out",
                    tagAt: "2027-01-02T20:00:00Z",
                })),
            },
        ],
    })),
    async act(page) {
        await page.locator(".oti-man").first().waitFor(WAIT);
    },
});

const evening = (playerId, position, team, started, snaps) => ({
    week: 1,
    day: "2026-08-13",
    gameId: "made-up-game",
    playerId,
    name: `A Made Up ${position} With A Long Name ${playerId}`,
    position,
    team,
    started,
    snaps,
    teamSnaps: 64,
    targets: 12,
    carries: 11,
    catches: 2,
    rushYards: 30,
    receivingYards: 20,
    passes: 0,
    completions: 0,
    passYards: 0,
    touchdowns: 1,
});

NEW_SCREENS.push({
    name: "Preseason",
    path: "/preseason/",
    before: answer("**/api/v1/preseason", () => ({
        season: 2026,
        current: true,
        lines: [
            evening("made-up-1", "QB", "KC", true, 30),
            evening("made-up-2", "RB", "KC", true, 18),
            evening("made-up-3", "WR", "DEN", false, null),
        ],
        satOut: [{ week: 1, playerId: "made-up-4", name: "Sat Out", position: "TE", team: "KC" }],
    })),
    async act(page) {
        await page.locator(".otpre-man").first().waitFor(WAIT);
        await button(page, "By club").click();
        await page.locator(".otpre-club summary").first().click();
        await page.locator(".otpre-sat summary").click();
    },
});
