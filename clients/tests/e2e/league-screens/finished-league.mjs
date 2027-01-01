import { readFileSync } from "node:fs";

import { playoffOddsOver, transactionsCard } from "../league-fixture.mjs";
import { json, userLeagues } from "../league-answers.mjs";

const LAST = JSON.parse(
    readFileSync(new URL("../../fixtures/nfl-playoffs.json", import.meta.url), "utf8"),
);
const LINES = [null, null, ["on", "Q3 4:12", "FOX"], ["before", null, "CBS"]];

/** Last season's first round in the middle of its weekend: two over, one on, three to come. */
const WILD_CARD = {
    ...LAST,
    ...{ status: "open", champion: null, current: 0 },
    rounds: LAST.rounds.map((round, n) => {
        if (n > 0) return { ...round, games: [], toBeDecided: round.games.length };
        const games = round.games.map((game, i) => {
            const line = LINES[Math.min(i, 3)];
            if (line === null) return game;
            const [state, time, channel] = line;
            const score = state === "on" ? {} : { awayScore: null, homeScore: null };
            const kickoff = "2027-01-17T21:30:00Z";
            return { ...game, ...score, state, time, channel, kickoff, winner: null, players: [] };
        });
        return { ...round, games };
    }),
};

/** Off-season rows on a laptop have room for their words. */
async function offSeasonRows(page) {
    const narrow = await page
        .locator(".otl-off .otl-menu-text")
        .evaluateAll((els) => els.filter((el) => el.getBoundingClientRect().width < 150).length);
    return narrow === 0 ? [] : [`${narrow} off-season rows squeeze their words`];
}

/** The recap and a closed tab borrow the Off-season page's rows. On a laptop each part of
 * theirs still stands under the last, over the whole page, with its names in full (#3214). */
async function onePerLine(page) {
    const { width, height } = page.viewportSize();
    if (width < 1100) return [];
    const wrong = [];
    for (const wide of [1366, 1440]) {
        await page.setViewportSize({ width: wide, height });
        const found = await page.evaluate(() => {
            const frame = document.querySelector(".otl-page.otl-off");
            const full = frame.getBoundingClientRect().width;
            const parts = [...frame.children].filter((one) => one.getClientRects().length > 0);
            const boxes = parts.map((one) => one.getBoundingClientRect());
            const beside = boxes.filter((box, i) => i > 0 && box.top < boxes[i - 1].bottom - 1);
            const awards = frame.querySelector(".otr-grid")?.getBoundingClientRect().width ?? full;
            const cut = [...frame.querySelectorAll(".otr-winner")].flatMap((name) => {
                const words = document.createTreeWalker(name, globalThis.NodeFilter.SHOW_TEXT);
                const broken = [];
                while (words.nextNode()) {
                    for (const word of words.currentNode.data.matchAll(/[^\s-]+/g)) {
                        const range = document.createRange();
                        range.setStart(words.currentNode, word.index);
                        range.setEnd(words.currentNode, word.index + word[0].length);
                        const lines = [...range.getClientRects()].map((box) => Math.round(box.top));
                        if (new Set(lines).size > 1) broken.push(word[0]);
                    }
                }
                return broken;
            });
            return { beside: beside.length, awards: Math.round(full - awards), cut };
        });
        if (found.beside > 0) wrong.push(`${wide} px: ${found.beside} parts stand beside another`);
        if (found.awards > 2)
            wrong.push(`${wide} px: the awards are ${found.awards} px too narrow`);
        if (found.cut.length > 0)
            wrong.push(`${wide} px: cut in the word: ${found.cut.join(", ")}`);
    }
    await page.setViewportSize({ width, height });
    return wrong;
}

/** A finished league: its first tab, its recap, and its card among all your leagues. */
const QUIET_WEEK = { state: "ok", start: "2026-12-29", end: "2027-01-04", weeks: 40, rows: [] };

/** The season's card with every team's points by how each player came, made up. */
function minuteCard(extremes) {
    const card = transactionsCard(extremes);
    const gap = card.teams.map(({ team }, i) => ({
        team,
        started: 1500 - 17 * i,
        could: { drafted: 1000 - 9 * i, added: 420 - 31 * ((i * 5) % 7), traded: 60 * (i % 3) },
        best: {
            drafted: { name: "Ada Example", points: 260 },
            added: { name: "Bo Sample", points: 141 },
        },
    }));
    return { ...card, season: 2026, gap };
}

/** A dynasty team's players with their values, made up. */
function dynastyRoster(extremes) {
    const long = extremes ? " Longname-Hyphenated" : "";
    const man = (n, name, position, value) => ({
        playerId: `${n}`,
        name: `${name}${long}`,
        position,
        team: "NYJ",
        age: 24,
        value,
    });
    return {
        format: "1qb",
        players: [
            man(1, "Ada Example", "RB", 7120),
            man(2, "Bo Sample", "WR", 5400),
            man(3, "Cy Madeup", "TE", 3210),
            man(4, "Di Fiction", "QB", 1200),
        ],
        rank: 3,
        teams: 12,
        total: extremes ? 116_930 : 16_930,
    };
}

function finishedScreens(extremes) {
    const more = extremes ? "-extremes" : "";
    const shared = {
        path: "/league/",
        extremes,
        state: {
            guillotine: false,
            name: "Office",
            status: "complete",
            draftId: "9001",
            hasPlayers: true,
        },
    };
    const over = (page) =>
        page.route("**/playoff-odds**", (route) => json(route, playoffOddsOver(extremes)));
    const first = async (page) => {
        await over(page);
        await page.reload();
        await page.getByText("Out in the semifinals").waitFor();
        await page.getByRole("button", { name: "Off-season", exact: true }).waitFor();
    };
    return [
        { ...shared, name: `league-off-season${more}`, act: first, verify: offSeasonRows },
        {
            // The NFL's own playoffs are still on (#3175).
            ...shared,
            name: `league-off-season-playoffs${more}`,
            act: async (page) => {
                await page.clock.setFixedTime(new Date("2027-01-17T20:00:00Z"));
                await page.route("**/api/v1/nfl/playoffs", (route) => json(route, WILD_CARD));
                await first(page);
                await page.getByText("Q3 4:12").waitFor();
            },
            verify: offSeasonRows,
        },
        {
            // The second visit: tabs of the pages that have something (#3175), the first
            // drawing's too, and an old address keeps its closed page.
            ...shared,
            name: `league-off-season-tabs${more}`,
            act: async (page) => {
                await first(page);
                const row = "Off-season Recap Standings History More";
                const words = () =>
                    page.evaluate(() =>
                        [...document.querySelectorAll(".otl-tabs button")]
                            .filter((one) => one.offsetWidth > 0)
                            .map((one) => one.textContent.trim())
                            .join(" "),
                    );
                await page.route("**/assets/**.js", (route) => route.abort());
                await page.reload();
                const drawn = await words();
                if (drawn !== row) throw new Error(`the first drawing has the tabs ${drawn}`);
                await page.unroute("**/assets/**.js");
                await page.reload();
                await page.getByRole("button", { name: "History", exact: true }).waitFor();
                await page.getByText("Out in the semifinals").waitFor();
                if ((await words()) !== row)
                    throw new Error(`the page has the tabs ${await words()}`);
            },
            verify: offSeasonRows,
        },
        {
            ...shared,
            name: `league-waivers-over${more}`,
            act: async (page) => {
                await first(page);
                await page.goto(`${page.url().split("#")[0]}#waivers`);
                await page.reload();
                await page.getByText("Waivers open again with week 1").waitFor();
                await page.getByRole("button", { name: "Go to Off-season" }).waitFor();
            },
            verify: onePerLine,
        },
        {
            // "In one minute" opens its pages, and the list under it says nothing twice (#3199).
            ...shared,
            name: `league-off-season-minute${more}`,
            act: async (page) => {
                const card = minuteCard(extremes);
                await page.route("**/transactions**", (route) => json(route, card));
                await page.route("**/league-news**", (route) => json(route, QUIET_WEEK));
                await first(page);
                await page.getByRole("button", { name: /^Lineups/ }).waitFor();
                await page.getByText("Nothing happened to your league").waitFor();
                await page.getByRole("heading", { name: "Your league", exact: true }).waitFor();
            },
            verify: offSeasonRows,
        },
        {
            // What a dynasty roster is worth (#3196); nothing moves when its answer comes.
            ...shared,
            name: `league-off-season-dynasty${more}`,
            state: { ...shared.state, leagueKind: "dynasty" },
            act: async (page) => {
                let answer;
                const held = new Promise((done) => (answer = done));
                await page.route("**/dynasty-roster**", async (route) => {
                    await held;
                    await json(route, dynastyRoster(extremes));
                });
                await first(page);
                await page.getByText("Adding up your roster").waitFor();
                const below = page.locator("#otl-still-title");
                const top = () =>
                    below.evaluate((one) => one.getBoundingClientRect().top + globalThis.scrollY);
                await page.getByRole("heading", { name: /to kickoff/ }).waitFor();
                const before = await top();
                answer();
                await page.getByRole("button", { name: "See the whole roster" }).waitFor();
                const moved = Math.abs((await top()) - before);
                if (!extremes && moved > 1) throw new Error(`the page moved by ${moved} px`);
            },
            verify: offSeasonRows,
        },
        {
            ...shared,
            name: `league-off-season-keeper${more}`,
            state: { ...shared.state, leagueKind: "keeper" },
            act: async (page) => {
                await first(page);
                await page.getByRole("link", { name: "Choose my keepers" }).waitFor();
            },
            verify: offSeasonRows,
        },
        {
            // In March the road to the draft stands under how the season ended (#2706).
            ...shared,
            name: `league-off-season-march${more}`,
            act: async (page) => {
                await page.clock.setFixedTime(new Date("2027-03-15T17:00:00Z"));
                await first(page);
                await page.getByRole("heading", { name: "Road to the draft" }).waitFor();
            },
            verify: offSeasonRows,
        },
        {
            ...shared,
            name: `league-recap-over${more}`,
            act: async (page) => {
                await first(page);
                await page.getByRole("button", { name: "See the season recap" }).click();
                await page.getByRole("heading", { name: /^Your (season|awards)$/ }).waitFor();
            },
            verify: onePerLine,
        },
        {
            ...shared,
            name: `leagues-over${more}`,
            act: async (page) => {
                await over(page);
                const ended = userLeagues(extremes).map((one) => ({ ...one, status: "complete" }));
                await page.route("**/sleeper/users/**", (route) => json(route, ended));
                await page.evaluate(() =>
                    globalThis.localStorage.setItem(
                        "ontheclock.league.count.v1",
                        JSON.stringify({ n: 2, at: Date.now() }),
                    ),
                );
                await page.reload();
                await page.getByText("Out in the semifinals").nth(1).waitFor();
            },
        },
    ];
}

export default function screens() {
    const list = [];
    list.push(...finishedScreens(false), ...finishedScreens(true));
    return list;
}
