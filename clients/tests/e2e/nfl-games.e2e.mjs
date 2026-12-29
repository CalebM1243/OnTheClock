// The "NFL games" page on a Sunday afternoon of a full week (issue #3077): a phone's first
// screen shows at least four games, every player named in a game that is on shows points,
// a tap on the card opens the game and a tap on a player opens him, and nothing is cut or
// reaches over the edge on a narrow phone or with large text.
//
//   npm run build:dashboard && node tests/e2e/nfl-games.e2e.mjs
//
// Made-up players and scores. OTC_SHOTS=<folder> also saves pictures. Every wait has a limit.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, layoutProblems, serve, targetProblems } from "./audit.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { bothLineups, lineupAdvice } from "./league-fixture.mjs";
import { textProblems } from "./text-audit.mjs";

/** The kinds of text fault large-text.e2e.mjs counts. */
const CUT = /drawn over|sticks out of|squeezed to|cut off/;
const SHOTS = process.env.OTC_SHOTS ?? null;
const DIST = fileURLToPath(new URL("../../dist/dashboard", import.meta.url));

const game = (away, home, more) => ({
    ...{ away, home, kickoff: "2026-12-20T18:00:00Z", state: "on", channel: "CBS" },
    ...{ awayScore: 14, homeScore: 10, time: "Q2 8:31", ball: home, redZone: false },
    ...{ awayRecord: "8-6", homeRecord: "9-5" },
    ...more,
});
const later = (away, home, kickoff, channel = "FOX") =>
    game(away, home, {
        ...{ state: "before", kickoff, channel },
        ...{ awayScore: null, homeScore: null, time: null, ball: null },
    });
const LATE = "2026-12-20T21:25:00Z";
/** Fourteen games in the order of the server, which knows nobody's players. */
const GAMES = [
    game("ATL", "CAR", { channel: "FOX", homeScore: 3 }),
    game("CHI", "DET", { time: "Q3 4:12", awayScore: 17, homeScore: 24 }),
    game("CLE", "CIN", { time: "Halftime", ball: null, awayRecord: "4-9-1" }),
    game("KC", "BUF", { time: "Q3 11:02", ball: "KC", redZone: true, homeScore: 21 }),
    game("MIN", "GB", { channel: "FOX" }),
    game("NYJ", "NE", { awayScore: 0, homeScore: 6 }),
    game("TEN", "HOU", { homeScore: 28 }),
    game("TB", "NO", { channel: "FOX", awayRecord: "10-4" }),
    later("ARI", "SF", LATE),
    later("DEN", "LAC", LATE, "CBS"),
    later("LV", "SEA", LATE),
    later("PHI", "DAL", LATE),
    later("PIT", "BAL", "2026-12-21T01:20:00Z", "NBC"),
    later("LAR", "MIA", "2026-12-22T01:15:00Z", "ESPN"),
];
const DISC =
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="30" fill="#5b7fa6"/></svg>';
const ON = new Set(GAMES.filter((g) => g.state === "on").flatMap((g) => [g.away, g.home]));

/** [name, position, club, points] of the starters, mine and theirs. */
const MINE = [
    ["Quinn Alphas", "QB", "KC", 18.3],
    ["Rex Runner", "RB", "DET", 11.4],
    ["Ron Rusher", "RB", "PHI", 0],
    ["Walt Wideout", "WR", "MIN", 6.2],
    ["Wes Catcher", "WR", "MIA", 0],
    ["Tom Endicott", "TE", "BUF", 3.1],
    ["Flynn Flexer", "WR", "HOU", 9.7],
    ["Ken Kicks", "K", "DET", 5],
    ["Sam Fourth", "RB", "DET", 2.2],
];
const THEIRS = [
    ["Quade Bravo", "QB", "DET", 21.6],
    ["Rafe Miller", "RB", "GB", 4.4],
    ["Roy Tackett", "RB", "SF", 0],
    ["Wade Underneath-Smith", "WR", "DET", 13.9],
    ["Will Sideline", "WR", "KC", 7.5],
    ["Ty Blocker", "TE", "PHI", 0],
    ["Finn Slotback", "WR", "NO", 1.8],
    ["Kit Booter", "K", "BAL", 0],
];
const men = (side, all) =>
    all.map(([name, position, team, scored], i) => ({
        ...{ playerId: `${side}${i}`, name, position, team, injury: null },
        ...{ projected: 8.5 + i, low: 4, high: 16, counted: null },
        ...(ON.has(team) ? { scored, locked: true } : {}),
    }));

function sunday() {
    const mine = men("m", MINE);
    const theirs = men("t", THEIRS);
    const seats = mine.map((player, i) => ({
        ...{ slot: player.position, mine: player, theirs: theirs[i] ?? null },
    }));
    const both = bothLineups();
    const bench = [{ ...mine[0], playerId: "b1", name: "Ben Waits", team: "CIN" }];
    return { ...both, seats, mine: { ...both.mine, bench }, theirs: { ...both.theirs, bench: [] } };
}

async function open(browser, base, device, large = false) {
    const page = await browser.newPage(device);
    const asked = [];
    await answerAll(page, false);
    // Club logos: a disc in place of each.
    await page.route("https://a.espncdn.com/**", (route) =>
        route.fulfill({ status: 200, contentType: "image/svg+xml", body: DISC }),
    );
    const { week } = lineupAdvice();
    await page.route("**/api/v1/nfl/games", (route) =>
        json(route, { week, scores: true, asOf: null, games: GAMES }),
    );
    await page.route("**/lineup/matchup**", (route) => {
        asked.push(route.request().url());
        return json(route, { ...sunday(), week });
    });
    page.setDefaultTimeout(WAIT);
    await page.goto(`${base}/league/`);
    await remember(page);
    await page.goto(`${base}/league/#nfl-games`);
    await page.reload();
    if (large)
        await page.evaluate(() => {
            document.documentElement.style.fontSize = "200%";
        });
    await page.locator(".otl-nfl-men").first().waitFor();
    await page.waitForTimeout(500);
    return { page, asked };
}

const picture = (page, name) =>
    SHOTS === null ? null : page.screenshot({ path: join(SHOTS, `${name}.png`) });

/** A finger on the middle of these words, whatever lies over them. */
async function tapAt(page, words) {
    const box = await words.boundingBox();
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
}

/** Games whose score line stands whole above the bar at the foot of the screen. */
const inFirstScreen = (page) =>
    page.evaluate(() => {
        const { innerHeight } = globalThis;
        const bars = [...document.querySelectorAll("nav, .ots-bar")]
            .filter((el) => globalThis.getComputedStyle(el).position === "fixed")
            .map((el) => el.getBoundingClientRect())
            .filter((box) => box.top > innerHeight / 2);
        const foot = Math.min(innerHeight, ...bars.map((box) => box.top));
        const lines = [...document.querySelectorAll("[data-nfl]")].map((card) =>
            (card.querySelector(".otl-nfl-top") ?? card).getBoundingClientRect(),
        );
        return {
            foot,
            whole: lines.filter((box) => box.bottom <= foot).length,
            tops: lines.slice(0, 5).map((box) => Math.round(box.top)),
        };
    });

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const server = await serve(DIST);
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
try {
    const { page, asked } = await open(browser, base, PHONE);
    const first = await inFirstScreen(page);
    check(first.whole >= 4, `four games on a phone's first screen (${JSON.stringify(first)})`);
    await picture(page, "phone");
    const without = await page.evaluate(() =>
        [...document.querySelectorAll(".otl-nfl-week:first-of-type .ot-taps")]
            .filter((man) => !/\d\.\d$/.test(man.textContent.trim()))
            .map((man) => man.textContent),
    );
    check(without.length === 0, `points for every player in a game on now: ${without.join()}`);
    check(asked.length === 1, `one request for both lineups, not one a player (${asked.length})`);
    const small = await targetProblems(page, ".otl-nfl", true);
    check(small.length === 0, `a finger's room for every button: ${small.join("; ")}`);

    // The score opens the game; a face opens the player; neither opens the other.
    const card = page.locator('[data-nfl="DET"]');
    await tapAt(page, card.locator(".otl-nfl-score").first());
    await page.getByRole("dialog").locator(".otl-box-score").waitFor();
    await page.keyboard.press("Escape");
    await page.getByRole("dialog").waitFor({ state: "detached" });
    await tapAt(page, card.getByText("R. Runner"));
    await page.getByRole("dialog", { name: /Rex Runner/ }).waitFor();
    check((await page.locator(".otl-box-score").count()) === 0, "a player's tap opens him only");
    await page.close();

    const narrow = { viewport: { width: 320, height: 568 }, hasTouch: true, isMobile: true };
    for (const [name, device, large] of [
        ["narrow", narrow, false],
        ["large", PHONE, true],
        ["laptop", DESKTOP, false],
    ]) {
        const { page: other } = await open(browser, base, device, large);
        const cut = [
            ...(await layoutProblems(other, ".otl-nfl", device.viewport.width)),
            ...(await textProblems(other)).filter((line) => CUT.test(line)),
        ];
        check(cut.length === 0, `nothing cut or over the edge, ${name}: ${cut.join("; ")}`);
        await picture(other, name);
        await other.close();
    }
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
