// "Your leagues" on a later visit (#1644): the cards stand where they ended up last time from
// the moment they are drawn, each as tall as it was, so nothing moves while the leagues are
// checked one after the other. The league with nothing to do is listed first by the site and
// belongs last, which on a first visit moves every card once the last answer is in.
//
//   npm run build:dashboard && node tests/e2e/leagues-order.e2e.mjs
//
// Made-up leagues whose answers come a quarter of a second late; nothing reaches the
// internet. Every wait has a limit, and the whole run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const LAPTOP = { viewport: { width: 1366, height: 768 } };
const LATE_MS = 250;
const ORDER_KEY = "ontheclock.league.order.v1";
const calm = { ...waiverAdvice(), moves: [], streams: [], irReturns: [], lockHold: "" };
const fine = { ...lineupAdvice(false, false, true), holes: [], changes: [] };
const LEAGUES = {
    "1180208371531350015": { name: "Family League", lineup: fine, waivers: calm },
    "1180208371531350016": { name: "Office League", lineup: lineupAdvice() },
    "1180208371531350017": { name: "College Friends", lineup: lineupAdvice() },
};
const LISTED = Object.values(LEAGUES).map(({ name }) => name);
const FINAL = ["Office League", "College Friends", "Family League"];

const late = () => new Promise((done) => setTimeout(done, LATE_MS));

async function answerAll(context) {
    await context.route(/sleepercdn\.com|espncdn\.com/, (route) => route.abort());
    await context.route("**/api/v1/**", async (route) => {
        const { pathname } = new URL(route.request().url());
        const json = (body, status = 200) =>
            route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
        await late();
        const one = /\/leagues\/(\d+)\/(lineup|waivers)$/.exec(pathname);
        if (one !== null) {
            const league = LEAGUES[one[1]];
            return json(one[2] === "lineup" ? league.lineup : (league.waivers ?? waiverAdvice()));
        }
        if (pathname.includes("/sleeper/users/"))
            return json(
                Object.entries(LEAGUES).map(([leagueId, { name }]) => ({
                    leagueId,
                    name,
                    teams: 12,
                    guillotine: false,
                    status: "in_season",
                })),
            );
        if (pathname.endsWith("/espn-leagues") || pathname.endsWith("/espn/leagues"))
            return json([]);
        return json({ detail: "Not in this test." }, 503);
    });
}

/** Signed in, in three leagues; and every move of what is on the page is noted, with the
 * cards' order and heights each time they are drawn anew. */
const prepare = (context) =>
    context.addInitScript(() => {
        const store = globalThis.localStorage;
        const put = (key, value) => store.setItem(key, JSON.stringify(value));
        if (store.getItem("ontheclock.league.count.v1") === null) {
            put("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
            put("ontheclock.league.v1", { leagueId: "1180208371531350016", username: "someone" });
            put("ontheclock.league.count.v1", { n: 3, at: Date.now() });
        }
        globalThis.seen = { shifts: [], cards: [] };
        new globalThis.PerformanceObserver((list) => {
            for (const entry of list.getEntries())
                if (!entry.hadRecentInput)
                    globalThis.seen.shifts.push({ at: entry.startTime, by: entry.value });
        }).observe({ type: "layout-shift", buffered: true });
        const look = () => {
            const cards = [...document.querySelectorAll(".ola-list > .ola-card")].map((card) => ({
                name: card.querySelector("h2")?.textContent ?? "",
                tall: Math.round(card.getBoundingClientRect().height),
                waiting: card.querySelector(".ola-wait") !== null,
            }));
            const last = globalThis.seen.cards.at(-1);
            if (cards.length > 0 && JSON.stringify(last?.cards) !== JSON.stringify(cards))
                globalThis.seen.cards.push({ at: globalThis.performance.now(), cards });
            globalThis.requestAnimationFrame(look);
        };
        globalThis.requestAnimationFrame(look);
    });

/** One visit: what was seen from the first card to the last answer. */
async function visit(context, url) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.goto(url);
    await page.getByText("2 of 3 leagues need something").waitFor();
    // Tuesday to Thursday each card then asks how last week ended and holds a place for the
    // line. A visit left before that answers would note a card as tall with the place.
    await page.waitForFunction(() => document.querySelector(".ola-list [data-wait]") === null);
    // The last answer is in: two more frames for anything it still moves.
    await page.waitForTimeout(300);
    const { shifts, cards } = await page.evaluate(() => globalThis.seen);
    const kept = await page.evaluate((key) => globalThis.localStorage.getItem(key), ORDER_KEY);
    await page.close();
    const first = cards[0];
    // What moved once the cards stood: the shapes before them are another screen.
    const moved = shifts.filter(({ at }) => at > first.at + 50).reduce((sum, s) => sum + s.by, 0);
    return {
        names: cards.map((drawn) => drawn.cards.map(({ name }) => name).join(", ")),
        first: first.cards,
        last: cards.at(-1).cards,
        moved: Number(moved.toFixed(3)),
        kept: JSON.parse(kept ?? "null"),
    };
}

const server = await serve(
    join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard"),
);
const url = `http://127.0.0.1:${server.address().port}/league/`;
const browser = await launchBrowser();
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["1366 px", LAPTOP],
    ]) {
        const context = await browser.newContext(device);
        await answerAll(context);
        await prepare(context);

        const once = await visit(context, url);

        check(
            once.names[0] === LISTED.join(", ") && once.names.at(-1) === FINAL.join(", "),
            `${name}, first visit: the cards are listed as the site lists them, then by what is due (${once.names.join(" → ")})`,
        );
        // The measure sees a move when there is one: without a note every card changes place.
        check(once.moved > 0.1, `${name}, first visit: that move is measured (${once.moved})`);
        const note = once.kept?.playing;
        check(
            note?.keys.length === 3 &&
                note.wide === device.viewport.width &&
                Object.values(note.tall).every((tall) => tall > 60),
            `${name}: the order and each card's height are kept (${JSON.stringify(note)})`,
        );

        const later = await visit(context, url);
        check(
            later.names.length > 0 && later.names.every((drawn) => drawn === FINAL.join(", ")),
            `${name}, later visit: the cards never change places (${later.names.join(" → ")})`,
        );
        check(
            later.first.every(({ waiting }) => waiting),
            `${name}, later visit: the cards were first drawn while every league was still to check`,
        );
        const grew = later.first.map(({ tall }, i) => later.last[i].tall - tall);
        check(
            grew.every((px) => Math.abs(px) <= 2),
            `${name}, later visit: a waiting card is as tall as it ends up (${grew.join(", ")} px)`,
        );
        check(
            later.moved <= 0.01,
            `${name}, later visit: nothing on the page moves while the leagues are checked (${later.moved})`,
        );
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
