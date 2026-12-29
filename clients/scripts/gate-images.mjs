// The pictures on the sign-in card of each gated page (issue #2532): the page's own best
// part, drawn from made-up answers, in both looks, as
// src/dashboard/public/gate/<page>-{light,dark}.webp. Run it after a page's look changes:
//
//     npm run build:dashboard && npm run gate:images
//
// Pass page names to redraw only those. Needs Chromium (OTC_CHROMIUM names a binary).
// Never run in CI: the pictures are checked in.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, serve } from "../tests/e2e/audit.mjs";
import { lineupAdvice } from "../tests/e2e/league-fixture.mjs";
import { remember } from "../tests/e2e/league-answers.mjs";
import { answers, TOKEN } from "../tests/e2e/screens.mjs";
import { adviceRecord, championOdds, EXTRA, invented, NAMES, scoringBoard } from "./gate-data.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "src/dashboard/public/gate");
const SCOUTING = readFileSync(join(root, "tests/fixtures/scouting-report.json"), "utf8");
const WIDTH = 390;
const HEIGHT = 320;
const SCALE = 1.5;
/** The most a picture may weigh; its quality steps down until it does. */
const MOST = 25_000;
const WAIT = 15_000;
/** Room above the first thing: a heading sits inside its card's padding, but a whole card is
 * closer than that to what stands before it, whose foot would show as a cut-off line. */
const ROOM = { inCard: 16, card: 8 };

/** Each picture: the page's folder and the first thing in the picture. */
const PAGES = {
    league: {
        path: "league/",
        at: ".otl-match",
        before: (page) =>
            page.route(
                (url) => url.pathname.endsWith("/lineup"),
                (route) =>
                    route.fulfill({
                        contentType: "application/json",
                        body: invented(JSON.stringify(ordinaryWeek())),
                    }),
            ),
    },
    "season-values": { path: "season-values/", at: "main ol" },
    "near-the-goal": { path: "near-the-goal/", at: ".otng-card" },
    "nfl-playoffs": { path: "nfl-playoffs/", at: ".nb-col h2" },
    "playoff-pool": { path: "playoff-pool/", at: "section[aria-labelledby=pp-best]" },
    moves: { path: "moves/", at: "h2" },
    today: { path: "today/", at: "h2" },
    depth: { path: "depth-watch/", at: "h2" },
    touchdowns: { path: "touchdowns/", at: "h2:has-text('Scored more')" },
    start: {
        path: "start/?players=1.2.3",
        at: "h2:has-text('Start ')",
    },
    board: { path: "board/", at: "text=In draft order", room: ROOM.card },
    ages: { path: "ages/", at: ".otag-four", room: ROOM.card },
    rounds: { path: "rounds/", at: ".otro-table", room: ROOM.card },
    rookies: { path: "rookies/", at: "text=2027 rookies" },
    scouting: { path: "scouting/", at: "h2:has-text('past season')" },
    schedule: { path: "schedule/", at: "h2:has-text('NFL schedule')" },
    teams: { path: "teams/", at: "h2:has-text('AFC East')" },
    scoring: {
        path: "scoring/",
        at: "text=Worth more here",
        before: (page) =>
            page.route("**/api/v1/board?**", (route) => {
                const ppr =
                    new URL(route.request().url()).searchParams.get("scoring") === "ppr" ? 1 : 0.5;
                return route.fulfill({
                    contentType: "application/json",
                    body: JSON.stringify(scoringBoard(ppr)),
                });
            }),
    },
    rewind: {
        path: "rewind/",
        at: "h2:has-text('Sunday Night League')",
        async act(page) {
            await page.evaluate(() =>
                globalThis.localStorage.setItem("ontheclock.rewind.user.v1", "someone"),
            );
            await page.reload();
            await page.getByRole("button", { name: /Sunday Night League/ }).click();
            await page.getByText("Where the advice differed").waitFor();
        },
    },
    dynasty: { path: "dynasty/", at: "text=Find a player" },
    outlook: { path: "outlook/", at: "main section, main ul" },
    rankings: { path: "rankings/", at: "main ol, main table" },
    timeout: { path: "how-long-out/", at: "h2:has-text('Hamstring')" },
    stats: { path: "stats/", at: "text=Draft advice vs the real managers" },
    strategies: { path: "strategies/", at: "text=Clearly hurts" },
    leaders: { path: "leaders/", at: "section.onl-card" },
    corrections: { path: "corrections/", at: ".osc-card:has(#osc-all-title)" },
    career: { path: "career/", at: "main .ots-card" },
    picks: { path: "picks/", at: "main section" },
    survivor: { path: "survivor/", at: ".onv-card" },
    offenses: { path: "offenses/", at: ".otof-card" },
    trending: { path: "trending/", at: "main section" },
    standings: { path: "standings/", at: "table" },
    roles: { path: "roles/", at: "main section" },
    season: {
        path: "season/",
        at: ".otss-title",
        before: (page) =>
            page.route("**/playoff-odds**", (route) =>
                route.fulfill({
                    contentType: "application/json",
                    body: JSON.stringify(championOdds()),
                }),
            ),
    },
    record: {
        path: "record/",
        at: "h2:has-text('Week 4')",
        before: (page) =>
            page.route("**/advice-record", (route) =>
                route.fulfill({
                    contentType: "application/json",
                    body: JSON.stringify(adviceRecord()),
                }),
            ),
    },
    injuries: { path: "injuries/", at: ".oti-games" },
    sunday: { path: "sunday-plan/", at: ".osp-game" },
    seasons: { path: "seasons/", at: "main ol, main ul" },
    "with-without": { path: "with-without/", at: ".otww-card" },
};

/** The browser tests' week is a playoff game with old projections and a lineup both sides
 * should fix, to hold the longest words. The picture shows a plain week instead. */
function ordinaryWeek() {
    const advice = lineupAdvice();
    delete advice.playoffs;
    return {
        ...advice,
        oddsSet: 0.48,
        oddsBest: 0.55,
        oddsIfTheyFix: null,
        pointsSet: 108.4,
        pointsBest: 112.4,
        opponentPoints: 109.6,
        holes: [],
        autoSubs: [],
        upside: null,
        projectionsAt: new Date().toISOString(),
    };
}

/** The test report names real players at each pick: each gets an invented name. */
const stars = (body) => {
    const seen = new Map();
    return body.replace(/"(playerName|name)": "([^"]+)"/g, (all, key, name) => {
        if (!seen.has(name)) seen.set(name, NAMES[seen.size % NAMES.length]);
        return `"${key}": "${seen.get(name)}"`;
    });
};

/** `page` whose answers carry invented names. */
const renaming = (page) => ({
    route: (pattern, handler) =>
        page.route(pattern, (route) =>
            handler({
                request: () => route.request(),
                abort: () => route.abort(),
                fulfill: (answer) =>
                    route.fulfill(
                        typeof answer.body === "string"
                            ? { ...answer, body: invented(answer.body) }
                            : answer,
                    ),
            }),
        ),
});

async function answered(page) {
    await answers(renaming(page));
    await page.route("**/api/v1/sleeper/leagues/*/scouting**", (route) =>
        route.fulfill({ contentType: "application/json", body: invented(stars(SCOUTING)) }),
    );
    for (const [pattern, body] of EXTRA) {
        await page.route(pattern, (route) =>
            route.fulfill({ contentType: "application/json", body: JSON.stringify(body) }),
        );
    }
}

/** The page as someone signed in with a league sees it, scrolled to nothing. */
async function open(page, base, { path, before, act }) {
    await answered(page);
    await before?.(page);
    await page.goto(`${base}/${path}`);
    await page.evaluate((token) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token, draftId: null, slots: {} }),
        );
        globalThis.localStorage.setItem(
            "ontheclock.setup.v1",
            JSON.stringify({ source: { kind: "sleeper", id: "1180208371531350016" } }),
        );
    }, TOKEN);
    await remember(page);
    await act?.(page);
}

/** A PNG re-encoded as WebP, by the browser, small enough. */
async function webp(page, png) {
    for (let quality = 0.8; quality > 0.2; quality -= 0.1) {
        const url = await page.evaluate(
            async ({ source, q }) => {
                const image = await globalThis.createImageBitmap(
                    await (await globalThis.fetch(source)).blob(),
                );
                const canvas = document.createElement("canvas");
                canvas.width = image.width;
                canvas.height = image.height;
                canvas.getContext("2d").drawImage(image, 0, 0);
                return canvas.toDataURL("image/webp", q);
            },
            { source: `data:image/png;base64,${png.toString("base64")}`, q: quality },
        );
        const bytes = Buffer.from(url.split(",")[1], "base64");
        if (bytes.length <= MOST) return bytes;
    }
    throw new Error("a picture stayed over 25 KB");
}

async function picture(browser, base, name, scheme) {
    const context = await browser.newContext({
        ...PHONE,
        // Tall, so the part wanted is above the bar at the foot without scrolling.
        viewport: { width: WIDTH, height: 1600 },
        deviceScaleFactor: SCALE,
        colorScheme: scheme,
        reducedMotion: "reduce",
    });
    context.setDefaultTimeout(WAIT);
    try {
        const page = await context.newPage();
        await open(page, base, PAGES[name]);
        const first = page.locator(PAGES[name].at).filter({ visible: true }).first();
        await first.waitFor().catch(async (error) => {
            await page.screenshot({ path: "/tmp/gate/fail.png" });
            throw error;
        });
        await page.waitForTimeout(700);
        const box = await first.boundingBox();
        const room =
            PAGES[name].room ?? (/^(h\d|text=)/.test(PAGES[name].at) ? ROOM.inCard : ROOM.card);
        const png = await page.screenshot({
            fullPage: true,
            clip: { x: 0, y: Math.max(box.y - room, 0), width: WIDTH, height: HEIGHT },
        });
        const bytes = await webp(page, png);
        writeFileSync(join(out, `${name}-${scheme}.webp`), bytes);
        console.log(`${name}-${scheme}.webp ${bytes.length}`);
    } finally {
        await context.close();
    }
}

async function main(names) {
    mkdirSync(out, { recursive: true });
    const server = await serve(join(root, "dist", "dashboard"), "/app");
    const base = `http://127.0.0.1:${server.address().port}/app`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    let failed = 0;
    try {
        for (const name of names) {
            for (const scheme of ["light", "dark"]) {
                await picture(browser, base, name, scheme).catch((error) => {
                    failed += 1;
                    console.error(`${name}-${scheme}: ${error.message.split("\n")[0]}`);
                });
            }
        }
    } finally {
        await browser.close();
        server.close();
    }
    if (failed > 0) process.exitCode = 1;
}

const watchdog = setTimeout(() => {
    console.error("gate-images: still running after five minutes, giving up");
    process.exit(2);
}, 300_000);
await main(process.argv.length > 2 ? process.argv.slice(2) : Object.keys(PAGES));
clearTimeout(watchdog);
