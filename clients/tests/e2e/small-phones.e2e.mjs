// The pages that list players in rows, on small phones with the longest names (#2266): a
// name keeps to one line, what gives way is the team that has him, a table that goes on to the
// right shows it, and with large text nothing is cut.
//
//   npm run build:dashboard && node tests/e2e/small-phones.e2e.mjs
//
// Nothing reaches the internet.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS;
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

// As long as both sites allow: 40 letters, with no space and with an emoji.
const TEAM = "Supercalifragilisticexpialidocious🏈Team";
const LONG = "Alexandrina Featherstonehaugh-Montgomery";

const clubs = ["ARI", "BUF", "CAR", "DEN", "KC", "NYJ"];
const streamers = {
    week: 11,
    weeks: [11, 12, 13, 14],
    scoring: "league",
    spots: ["DEF", "K"],
    projectionsRead: true,
    linesAt: null,
    rows: clubs.map((team, at) => ({
        team,
        name: at === 1 ? LONG : `${team} defense`,
        opponentTotal: 20,
        started: false,
        holder: "taken",
        holderName: TEAM,
        cells: [11, 12, 13, 14].map((week) => ({
            week,
            bye: false,
            home: true,
            opponent: "BUF",
            points: 11.5,
        })),
    })),
};
const leader = (playerId, name) => ({
    playerId,
    name,
    position: "QB",
    team: "KC",
    opponent: "DEN",
    home: true,
    points: 31.4,
    line: null,
    status: "taken",
    owner: TEAM,
});
const leaders = {
    unread: false,
    season: 2026,
    week: 16,
    latest: 16,
    soFar: false,
    positions: [{ position: "QB", players: [leader("1", "Sam Sample")] }],
    best: [{ slot: "QB", player: leader("2", LONG) }],
    total: 59.5,
    yours: 41.2,
};

const roles = {
    through: 4,
    enough: true,
    startersRest: false,
    rows: [
        {
            playerId: "1",
            espnId: null,
            name: LONG,
            position: "WR",
            team: "SEA",
            way: "up",
            weeks: [3, 4],
            snapsBefore: 38,
            snapsNow: 71,
            targetsBefore: 3,
            targetsNow: 8,
            carriesBefore: 0,
            carriesNow: 0,
            leftEarly: [],
        },
    ],
    newTeam: [],
};
const luck = (name) => ({
    playerId: name,
    name,
    position: "RB",
    team: "KC",
    games: 11,
    touchdowns: 14,
    expected: 8.3,
    difference: 5.7,
    points: 182.4,
    expectedPoints: 164.1,
});
const touchdowns = { season: 2026, throughWeek: 15, more: [luck(LONG)], fewer: [] };

const corrections = {
    season: 2026,
    weeks: [15],
    week: 15,
    copied: true,
    comparedAt: "2026-12-24T15:00:00Z",
    players: [
        {
            playerId: "1",
            name: LONG,
            position: "WR",
            team: "KC",
            stats: [{ stat: "rec_yd", before: 101, after: 100 }],
            before: 12.1,
            after: 12,
        },
    ],
};
const start = {
    week: 9,
    message: null,
    asOf: null,
    rainPending: false,
    players: [
        {
            playerId: "1",
            name: LONG,
            position: "WR",
            team: "KC",
            opponent: "BUF",
            home: true,
            kickoff: "2026-11-08T18:00:00Z",
            injury: null,
            projected: 14.2,
            counted: null,
            rain: null,
            why: null,
        },
    ],
};

const PAGES = [
    { page: "streamers", answer: streamers, path: "/streamers", ready: ".ost-grid tbody tr" },
    { page: "leaders", answer: leaders, path: "/week-leaders", ready: ".onl-row" },
    { page: "roles", answer: roles, path: "/nfl/roles", ready: ".otro-row" },
    { page: "touchdowns", answer: touchdowns, path: "/touchdown-luck", ready: ".ot-td-list li" },
    { page: "corrections", answer: corrections, path: "/corrections", ready: ".osc-players li" },
    {
        page: "start",
        answer: start,
        path: "/start",
        ready: ".ot-start-list li",
        query: "?players=1.2",
    },
];

/** Names that take more than one line, and how tall the tallest row is. */
const measure = (page) =>
    page.evaluate(() => {
        const lines = (e) =>
            Math.round(
                e.getBoundingClientRect().height /
                    parseFloat(globalThis.getComputedStyle(e).lineHeight),
            );
        const names = [...document.querySelectorAll(".ot-keep, .ot-keeps .op-name")];
        const short = names.filter((e) => e.textContent.endsWith(" defense"));
        return {
            names: names.length,
            broken: names.filter((e) => lines(e) > 1).map((e) => e.textContent),
            tallest: Math.max(
                ...[...document.querySelectorAll(".ost-grid tbody th")].map((e) => e.clientHeight),
                0,
            ),
            wide: document.documentElement.scrollWidth - globalThis.screen.width,
            text: document.body.textContent,
            cutShort: short.filter((e) => e.scrollWidth > e.clientWidth).map((e) => e.textContent),
        };
    });

const { server, base } = await serve(join(root, "dist/dashboard"), "/app").then((s) => ({
    server: s,
    base: `http://127.0.0.1:${s.address().port}/app`,
}));
const browser = await launchBrowser();
try {
    for (const { page: name, answer, path, ready, query = "" } of PAGES) {
        for (const width of [320, 360, 390]) {
            const context = await browser.newContext({
                viewport: { width, height: 700 },
                hasTouch: true,
                isMobile: true,
            });
            const page = await context.newPage();
            page.setDefaultTimeout(WAIT);
            await page.addInitScript(() =>
                globalThis.localStorage.setItem(
                    "ontheclock.dashboard.v1",
                    JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
                ),
            );
            await page.route(/^https:\/\//, (route) => route.fulfill({ status: 404 }));
            await page.route("**/api/**", (route) =>
                new globalThis.URL(route.request().url()).pathname.endsWith(path)
                    ? route.fulfill({ json: answer })
                    : route.fulfill({ status: 404, json: {} }),
            );
            await page.goto(`${base}/${name}/${query}`);
            await page.locator(ready).first().waitFor();
            const at = `${name} at ${width} px`;
            const found = await measure(page);
            check(found.names > 0, `${at}: the names are marked to keep one line`);
            check(found.broken.length === 0, `${at}: no name breaks ${found.broken}`);
            check(found.wide <= 0, `${at}: nothing runs off the side (${found.wide})`);
            check(
                found.text.includes(LONG) && (answer !== streamers || found.text.includes(TEAM)),
                `${at}: all text is there`,
            );
            if (name === "streamers") {
                check(
                    found.tallest <= 60,
                    `${at}: no row is taller than two lines (${found.tallest})`,
                );
                check(
                    found.cutShort.length === 0,
                    `${at}: a short name is whole ${found.cutShort}`,
                );
            }
            if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}-${width}.png`) });
            // Twice the text: names wrap again, so nothing is cut away.
            // The browser's own text size, which limits in em follow (a style on the page would not).
            const devtools = await context.newCDPSession(page);
            await devtools.send("Page.setFontSizes", { fontSizes: { standard: 32 } });
            const cut = await page.evaluate(() =>
                [...document.querySelectorAll(".ot-keep, .ot-keeps .op-name, .ot-cut")]
                    .filter((e) => e.scrollWidth > e.clientWidth + 1)
                    .map((e) => `${e.className} ${e.scrollWidth}>${e.clientWidth}`),
            );
            check(width !== 320 || cut.length === 0, `${at}, large text: nothing is cut ${cut}`);
            await context.close();
        }
    }
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
