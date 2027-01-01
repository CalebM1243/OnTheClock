// This week and Lineup on a laptop are not the phone layout pulled wide (issue #1833), at
// 1366 and 1920 px:
//  - the score card keeps the two scores together at the left, and the chance to win is its
//    second figure at the right (40 px or more), with its bar under it;
//  - with nothing to do, the card is as tall as its one line and Around the league follows it;
//  - every game of a 12-team league stands open there, without a tap (issue #1962);
//  - once games have started, the chart column of Best lineup draws each player's points so
//    far, with a tick at the score they point to while he plays, and keeps its scale.
//
//   npm run build:dashboard && npm run build:demo && node tests/e2e/laptop-week.e2e.mjs
//
// Nothing reaches the internet: the builds are served from 127.0.0.1 and every request the
// pages make is answered here. Every wait has a limit, and the run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";
import { phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WIDTHS = [1366, 1920];
/** Points so far for the first seats: four games over, three on. */
const SCORED = [24.3, 6.1, 19.8, 11.2, 9.4, 3.2, 14.6];
const OVER = 4;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const json = (route, body) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

/** Other answers for one page, by the end of the address. */
const answered = (answers) => (page) =>
    page.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        const end = Object.keys(answers).find((one) => pathname.endsWith(one));
        return end === undefined ? route.fallback() : json(route, answers[end]);
    });

/** A week with nothing to change and no pickup worth making. */
const QUIET = answered({
    "/lineup": { ...lineupAdvice(false, false, true), startersKnown: true },
    "/waivers": { ...waiverAdvice(), moves: [], irReturns: [], lockHold: "" },
});

/** A quiet week in a 12-team league. */
function twelveTeams() {
    const side = (id) => ({
        teamId: String(id),
        name: `Gridiron Gurus ${id}`,
        points: 60 + id,
        left: 3,
    });
    const games = [1, 3, 5, 7, 9, 11].map((id) => ({ first: side(id), second: side(id + 1) }));
    return {
        ...lineupAdvice(false, false, true),
        startersKnown: true,
        around: { games, ranked: [], idle: [], asOf: null, before: false },
    };
}

/** A Sunday afternoon: four of your games over, three on, the rest to come; nothing to change,
 * so Best lineup has the card's whole width. */
function sunday() {
    const advice = { ...lineupAdvice(false, false, true), closeCalls: [], autoSubs: [] };
    advice.best = advice.best.map((seat, i) => {
        if (seat.player === null || i >= SCORED.length) return seat;
        const scored = SCORED[i];
        const rest =
            i < OVER
                ? { projected: scored, low: scored, high: scored }
                : { projected: scored + 6, low: scored, high: scored + 14 };
        return { ...seat, player: { ...seat.player, locked: true, scored, ...rest } };
    });
    advice.live = {
        points: 88.6,
        opponentPoints: 85.4,
        left: 5,
        opponentLeft: 2,
        rough: true,
        unscored: false,
        ended: false,
        known: true,
        asOf: null,
    };
    return advice;
}

/** The boxes of the first element of each selector, and the chance's font size. */
const measure = (page, selectors) =>
    page.evaluate((all) => {
        const out = {};
        for (const [name, selector] of Object.entries(all)) {
            const found = document.querySelector(selector);
            if (found === null) continue;
            const { left, right, top, bottom, width, height } = found.getBoundingClientRect();
            const size = Number.parseFloat(globalThis.getComputedStyle(found).fontSize);
            out[name] = { left, right, top, bottom, width, height, size };
        }
        return out;
    }, selectors);

async function open(context, url, before, tab) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await before?.(page);
    await page.goto(url);
    await settled(page);
    if (tab !== undefined) {
        await page.getByRole("button", { name: tab, exact: true }).first().click();
        await page.mouse.move(0, 0);
        await settled(page);
    }
    return page;
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const url = `http://127.0.0.1:${site.address().port}/league/`;

try {
    for (const width of WIDTHS) {
        const context = await phone(browser, { viewport: { width, height: 900 } });
        const at = `${width} px`;

        // The score card.
        let page = await open(context, url);
        const card = await measure(page, {
            mine: '.otl-match .otl-mside[data-you="true"] .otl-mside-pts',
            theirs: '.otl-match .otl-mside[data-you="false"] .otl-mside-pts',
            chance: ".otl-match > .otl-odds-line strong",
            said: ".otl-match > .otl-odds-line",
            bar: ".otl-match > .otl-chance",
            whole: ".otl-match",
        });
        check(
            card.mine && card.theirs && card.chance && card.bar,
            `${at}: the score card is drawn`,
        );
        const apart = card.theirs.left - card.mine.right;
        check(apart > 0 && apart < 160, `${at}: the two scores stand together (${apart} px apart)`);
        check(
            card.theirs.right < card.whole.left + card.whole.width * 0.62,
            `${at}: the scores keep to the left of the card`,
        );
        check(card.chance.size >= 40, `${at}: the chance is ${card.chance.size} px, 40 or more`);
        check(
            card.chance.left > card.theirs.right && card.chance.size < card.mine.size,
            `${at}: the chance is the second figure, right of the scores`,
        );
        check(
            card.bar.top >= card.said.bottom - 1 && Math.abs(card.bar.left - card.said.left) < 2,
            `${at}: the bar is under the chance`,
        );
        check(
            card.bar.right <= card.whole.right && card.bar.width > 300,
            `${at}: the bar fits beside the scores (${Math.round(card.bar.width)} px)`,
        );
        await page.close();

        // Nothing to do.
        page = await open(context, url, QUIET);
        await page.getByText("Nothing to do right now.").waitFor();
        const quiet = await measure(page, {
            card: ".otl-week.otl-flat",
            around: ".otl-otherscores",
            starters: ".otl-starters",
        });
        check(
            quiet.card.height <= 64,
            `${at}: the quiet card is one line tall (${quiet.card.height})`,
        );
        check(
            quiet.around.top - quiet.card.bottom < 24 &&
                Math.abs(quiet.around.left - quiet.card.left) < 1,
            `${at}: Around the league follows it in the left column`,
        );
        check(
            quiet.starters.height > quiet.card.height * 2,
            `${at}: the starters keep their height`,
        );
        await page.close();

        // A 12-team league: six games, all on the screen.
        page = await open(context, url, answered({ "/lineup": twelveTeams() }));
        await page.locator(".otl-games > li").nth(5).waitFor();
        const games = await page.evaluate(() =>
            [...document.querySelectorAll(".otl-games > li")].map((one) => {
                const box = one.getBoundingClientRect();
                return box.height > 0 && box.width > 0;
            }),
        );
        check(
            games.length === 6 && games.every(Boolean),
            `${at}: all six games show without a tap (${games})`,
        );
        check(
            (await page.locator(".otl-strip, .otl-allscores").count()) === 0,
            `${at}: no row of cards and no button`,
        );
        await page.close();

        // Lineup during games.
        page = await open(context, url, answered({ "/lineup": sunday() }), "Lineup");
        await page.locator(".otl-seats .otl-sofar").first().waitFor();
        const rows = await page.evaluate(() =>
            [...document.querySelectorAll(".otl-seats tbody tr:not(.otl-group)")].map((row) => {
                const cell = row.querySelector(".otl-range");
                const bar = cell?.querySelector(".otl-range-bar") ?? null;
                const fill = bar && globalThis.getComputedStyle(bar, "::before");
                const tick = bar && globalThis.getComputedStyle(bar, "::after");
                return {
                    shown: cell !== null && cell.getBoundingClientRect().width > 100,
                    kind:
                        bar === null
                            ? "none"
                            : bar.classList.contains("otl-sofar")
                              ? "sofar"
                              : "range",
                    fill: fill ? Number.parseFloat(fill.width) : 0,
                    left: fill ? Number.parseFloat(fill.left) : 0,
                    color: fill?.backgroundColor ?? "",
                    tick: tick ? tick.content !== "none" : false,
                    pts: Number.parseFloat(row.querySelector(".otl-seat-pts")?.textContent ?? ""),
                };
            }),
        );
        const begun = rows.slice(0, SCORED.length);
        check(
            rows.every((row) => row.shown),
            `${at}: the chart column is shown`,
        );
        check(
            begun.every((row) => row.kind === "sofar" && row.left === 0 && row.fill > 0),
            `${at}: ${begun.length} started rows draw points so far from 0, none is empty`,
        );
        const perPoint = begun.map((row) => row.fill / row.pts);
        check(
            Math.max(...perPoint) - Math.min(...perPoint) < 0.5,
            `${at}: the bars are on one scale`,
        );
        check(
            begun.every((row, i) => row.tick === i >= OVER),
            `${at}: a tick at the projection while he plays, none once his game is over`,
        );
        const later = rows.filter((row) => row.kind === "range");
        check(later.length > 0, `${at}: a game still to come keeps its range (${later.length})`);
        check(
            new Set(rows.filter((row) => row.kind !== "none").map((row) => row.color)).size === 1,
            `${at}: every bar is the one quiet color`,
        );
        const scale = await page.locator(".otl-seats thead .otl-range-scale i").count();
        check(scale >= 3, `${at}: the scale stays (${scale} marks)`);
        const wide = await page.evaluate(
            () => document.documentElement.scrollWidth - globalThis.innerWidth,
        );
        check(wide <= 0, `${at}: the page is no wider than the screen`);
        await page.close();
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
}
