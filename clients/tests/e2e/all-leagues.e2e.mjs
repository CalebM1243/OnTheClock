// The page of all leagues (issue #1348): two Sleeper and two ESPN leagues, one of them a
// guillotine league and one with nothing to do. Every league's first job here is the first
// job on that league's own This week, and the page is clean on phones and a laptop in dark
// and in light. Two Yahoo leagues are listed with them only where the server says Yahoo is
// switched on for the person (issue #1466); otherwise Yahoo is not even asked.
//
//   npm run build:dashboard && node tests/e2e/all-leagues.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { pressCorners } from "./corner-press.mjs";
import { PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";
import { NFL_SCHEDULE } from "./screens.mjs";
import { sundayMatchup } from "./your-players-fixture.mjs";

const TINY = { viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true };
const LAPTOP = { viewport: { width: 1366, height: 768 } };
const LONG = "The Extraordinarily Long League Name of Old Friends From School";
const calm = { ...waiverAdvice(), moves: [], streams: [], irReturns: [], lockHold: "" };
const fine = { ...lineupAdvice(false, false, true), holes: [], changes: [] };

/** Games under way that ESPN was last read before: the card says when its scores are from. */
const behind = (advice) => ({
    ...advice,
    live: {
        asOf: "2026-12-27T17:22:00Z",
        ended: false,
        known: true,
        left: 3,
        opponentLeft: 2,
        opponentPoints: 18.5,
        points: 38.9,
        rough: false,
        unscored: true,
    },
});

const LEAGUES = {
    "1180208371531350016": { site: "sleeper", name: "Office League", lineup: lineupAdvice() },
    "1180208371531350017": {
        site: "sleeper",
        name: "Last One Standing",
        lineup: lineupAdvice(false, true),
    },
    424242: { site: "espn", name: LONG, lineup: behind(lineupAdvice(true)) },
    434343: { site: "espn", name: "Family League", lineup: behind(fine), waivers: calm },
    471000006288: { site: "yahoo", name: LONG.replace("Old", "New"), lineup: lineupAdvice(true) },
    471000090210: { site: "yahoo", name: "Work League", lineup: lineupAdvice() },
};

/** Every address under /yahoo/ that a page asked for. */
const askedYahoo = [];

const of = (site) => Object.entries(LEAGUES).filter(([, league]) => league.site === site);

async function answerAll(page) {
    const json = (route, body, status = 200) =>
        route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    await page.route(/sleepercdn\.com|espncdn\.com/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        if (pathname.includes("/yahoo/")) askedYahoo.push(pathname);
        if (pathname.endsWith("/yahoo/leagues"))
            return json(
                route,
                of("yahoo").map(([leagueId, { name }]) => ({
                    leagueId,
                    name,
                    teams: 12,
                    season: "2026",
                    status: "in_season",
                })),
            );
        const one = /\/leagues\/(\d+)\/(lineup|waivers)$/.exec(pathname);
        if (one !== null) {
            const league = LEAGUES[one[1]];
            return json(
                route,
                one[2] === "lineup" ? league.lineup : (league.waivers ?? waiverAdvice()),
            );
        }
        if (pathname.includes("/sleeper/users/"))
            return json(
                route,
                of("sleeper").map(([leagueId, { name }]) => ({
                    leagueId,
                    name,
                    teams: 12,
                    guillotine: false,
                    status: "in_season",
                })),
            );
        if (pathname.endsWith("/practice/espn-leagues"))
            return json(
                route,
                of("espn").map(([leagueId, { name }]) => ({ leagueId, name })),
            );
        if (pathname.endsWith("/espn/leagues"))
            return json(
                route,
                of("espn").map(([leagueId]) => ({
                    leagueId,
                    season: 2026,
                    readAt: new Date().toISOString(),
                    teams: 12,
                    slots: {},
                    guillotine: false,
                    drafted: true,
                    seasonOver: false,
                })),
            );
        const two = /\/leagues\/(\d+)\/lineup\/matchup$/.exec(pathname);
        if (two !== null) return json(route, matchup(LEAGUES[two[1]].lineup));
        return json(route, { detail: "Not in this test." }, 503);
    });
}

/** Both lineups of a league: the other team starts your first man. */
function matchup(lineup) {
    const seats = lineup.best.map(({ slot, player }, i) => ({
        slot,
        mine: player,
        theirs: i === 0 ? player : null,
    }));
    const side = { bench: [], name: "Them", projected: 100, scored: null, shown: "set" };
    return {
        week: lineup.week,
        current: true,
        seats,
        mine: { ...side, teamId: "1" },
        theirs: { ...side, teamId: "2" },
    };
}

const remember = (page) =>
    page.addInitScript((league) => {
        const store = globalThis.localStorage;
        const put = (key, value) => store.setItem(key, JSON.stringify(value));
        if (store.getItem("ontheclock.league.count.v1") !== null) return;
        put("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
        put("ontheclock.league.v1", { leagueId: league, username: "someone" });
        put("ontheclock.league.count.v1", { n: 4, at: Date.now() });
    }, "1180208371531350016");

/** What each league makes of the made-up Sunday. */
const SUNDAY = {
    "1180208371531350016": {},
    "1180208371531350017": { more: 1.4, sits: ["Rico Birch"], against: ["Ty Cedar", "Kai Ivy"] },
    424242: { site: "espn", more: 0.6, against: ["Amon-Ra St. Elm"] },
    434343: { site: "espn", more: 0.6 },
};

/** In the page: the players whose whole name stands above the bar at a phone's foot. */
function namesInView() {
    const reaches = (el) => {
        const { left, bottom } = el.getBoundingClientRect();
        const there = document.elementFromPoint(left + 4, bottom - 2);
        return there !== null && el.closest(".olp-row").contains(there);
    };
    return [...document.querySelectorAll(".olp-words > strong")].filter(reaches).length;
}

/** In the page: rows whose words lie over each other, are cut or leave their card. */
function rowFaults() {
    const found = [];
    for (const row of document.querySelectorAll(".olp-row")) {
        const name = row.querySelector("strong").textContent;
        const box = (selector) => row.querySelector(selector)?.getBoundingClientRect();
        const [words, line, points] = [box(".olp-words"), box(".olp-held"), box(".olp-points")];
        const edge = row.getBoundingClientRect().right;
        if (line.top < words.bottom - 2) found.push(`${name}: his line lies over his name`);
        for (const part of [words, line, points])
            if (part && part.right > edge + 1) found.push(`${name}: out of his card`);
        if (points && points.left < line.right - 1 && points.top < line.bottom - 1)
            found.push(`${name}: his points lie over his line`);
    }
    return found;
}

/** What a card or a row starts with: who to start or add. */
const title = (text) => (text ?? "").replace(/\s+/g, " ").trim();

/** In the page: how far it slides sideways, and every word of four letters or more that
 * stands on two lines (words kept for screen readers aside). */
function wideOrSplit() {
    const found = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth)
        found.push(`${root.scrollWidth - root.clientWidth} px too wide`);
    const walker = document.createTreeWalker(document.body, globalThis.NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
        const box = node.parentElement;
        if (box.closest(".ot-sr, .otl-sr, script, style, noscript")) continue;
        for (const word of node.textContent.matchAll(/\p{L}{4,}/gu)) {
            const range = document.createRange();
            range.setStart(node, word.index);
            range.setEnd(node, word.index + word[0].length);
            const tops = new Set([...range.getClientRects()].map((r) => Math.round(r.top)));
            if (tops.size > 1) found.push(word[0]);
        }
    }
    return found;
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(
    join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard"),
);
const url = `http://127.0.0.1:${server.address().port}/league/`;
const settled = (page) =>
    page.getByText("3 of 4 leagues need something").waitFor({ timeout: WAIT });
try {
    for (const colorScheme of ["dark", "light"])
        for (const [name, device] of [
            ["390 px", PHONE],
            ["320 px", SMALL_PHONE],
            ["1366 px", LAPTOP],
        ]) {
            const context = await browser.newContext({ ...device, colorScheme });
            const page = await context.newPage();
            await answerAll(page);
            await remember(page);
            await page.goto(url);
            await settled(page);
            const notes = page.getByText(/ESPN · scores from \w{3} \d+:22/);
            await notes.nth(1).waitFor({ timeout: WAIT });
            const beside = await notes.nth(1).evaluate((note) => {
                const title = note.previousElementSibling;
                const { right } = title.getBoundingClientRect();
                const button = title.firstElementChild;
                return (
                    note.getBoundingClientRect().left - right < 12 &&
                    button.scrollWidth <= button.clientWidth
                );
            });
            check(beside, `${name}: the note stands beside a short name, which is whole`);
            if (process.env.SHOTS)
                await page.screenshot({
                    path: `${process.env.SHOTS}/${name.replace(" ", "")}-${colorScheme}.png`,
                });
            const found = await pageProblems(page, ".ots-frame", device);
            if (found.length > 0) console.log(found);
            check(
                found.length === 0,
                `all leagues, ${name}, ${colorScheme}: no layout or a11y problem`,
            );
            await context.close();
        }

    // The row for another league's draft (issue #1484), over a League tab.
    for (const colorScheme of ["dark", "light"])
        for (const [name, device] of [
            ["390 px", PHONE],
            ["320 px", SMALL_PHONE],
            ["1366 px", LAPTOP],
        ]) {
            const context = await browser.newContext({ ...device, colorScheme });
            const page = await context.newPage();
            await answerAll(page);
            await remember(page);
            await page.addInitScript((league) => {
                const start = Date.now() + 19 * 60_000;
                const draft = { platform: "sleeper", leagueId: "99", name: league };
                const drafts = [{ ...draft, draftId: "222", start, onNow: false }];
                const note = JSON.stringify({ at: Date.now(), drafts });
                globalThis.localStorage.setItem("ontheclock.league.drafts.v1", note);
            }, LONG);
            await page.goto(`${url}#lineup`);
            await page.getByRole("link", { name: "Open the draft" }).waitFor({ timeout: WAIT });
            const found = await pageProblems(page, ".ots-frame", device);
            if (found.length > 0) console.log(found);
            check(
                found.length === 0,
                `another draft's row, ${name}, ${colorScheme}: no layout or a11y problem`,
            );
            if (process.env.OTC_PICTURES)
                await page.screenshot({
                    path: join(
                        process.env.OTC_PICTURES,
                        `row-${device.viewport.width}-${colorScheme}.png`,
                    ),
                });
            await context.close();
        }

    const context = await browser.newContext(PHONE);
    const page = await context.newPage();
    await answerAll(page);
    await remember(page);
    await page.goto(url);
    await settled(page);
    // A finger beside a league's name opens the league, on every kind of card (#3215).
    const corners = await pressCorners(page, { touch: true, selector: ".ola-open", every: true });
    check(
        corners.pressed > 1 && corners.missed.length === 0,
        `${corners.pressed} cards pressed in their corner, missed: ${corners.missed}`,
    );
    const cards = await page.locator(".ola-card").evaluateAll((all) =>
        all.map((card) => ({
            name: card.querySelector("h2")?.textContent,
            job: card.querySelector(".ola-job strong")?.textContent ?? null,
        })),
    );
    check(cards.length === 4, "all leagues: four cards");
    check(cards.at(-1).name === "Family League", "all leagues: nothing to do comes last");
    for (const card of cards) {
        await page.getByRole("button", { name: card.name, exact: true }).click();
        await page.getByRole("heading", { level: 1, name: "This week" }).waitFor({ timeout: WAIT });
        await page.locator(".otl-weekpage h2").first().waitFor({ timeout: WAIT });
        if (card.job === null) {
            await page.getByText("Nothing to do right now").first().waitFor({ timeout: WAIT });
            check(
                (await page.locator(".otl-job").count()) === 0,
                `${card.name}: nothing to do there either`,
            );
        } else {
            const first = page.locator(".otl-job").first();
            await first.waitFor({ timeout: WAIT });
            const there = title(await first.textContent());
            check(
                there.startsWith(title(card.job)),
                `${card.name}: the same first job on its own page`,
            );
        }
        const focused = await page.evaluate(() => document.activeElement?.tagName);
        check(focused !== "BODY", `${card.name}: focus is on the page that opened`);
        await page.getByRole("button", { name: "Back to All leagues" }).click();
        await settled(page);
    }
    await context.close();

    // "Your players" (issue #2036): one list of everyone's players, from Your leagues.
    for (const colorScheme of ["dark", "light"])
        for (const [name, device, text] of [
            ["390 px", PHONE, null],
            ["320 px", SMALL_PHONE, null],
            ["320 px, large text", SMALL_PHONE, "200%"],
            ["1366 px", LAPTOP, null],
        ]) {
            const context = await browser.newContext({ ...device, colorScheme });
            const page = await context.newPage();
            await answerAll(page);
            await remember(page);
            await page.goto(url);
            await settled(page);
            if (text !== null)
                await page.addStyleTag({ content: `html { font-size: ${text} !important; }` });
            await page.getByRole("button", { name: "Your players" }).click();
            await page.getByText(/^Counted \d of 4 leagues$/).waitFor({ timeout: WAIT });
            const row = page.locator(".olp-row summary").first();
            await row.click();
            await page.locator(".olp-row a").first().waitFor({ timeout: WAIT });
            if (process.env.SHOTS)
                await page.screenshot({
                    path: `${process.env.SHOTS}/players-${name.replaceAll(/\W+/g, "")}-${colorScheme}.png`,
                    fullPage: true,
                });
            const found = await pageProblems(page, ".ots-frame", device);
            if (found.length > 0) console.log(found);
            check(
                found.length === 0,
                `your players, ${name}, ${colorScheme}: no layout or a11y problem`,
            );
            if (name === "390 px" && colorScheme === "dark") {
                await page.locator(".olp-row a").first().click();
                await page
                    .getByRole("heading", { level: 1, name: "Lineup" })
                    .waitFor({ timeout: WAIT });
                await page.goBack();
                await page.getByText(/^Counted \d of 4 leagues$/).waitFor({ timeout: WAIT });
                await page.getByRole("button", { name: "Back to Your leagues" }).click();
                await settled(page);
                check(true, "your players: a league's line opens its lineup, and Back returns");
            }
            await context.close();
        }

    // A Sunday with games over, on and to come (issue #3075): a phone's first screen has seven
    // of your players, starters first, and nothing of a row is cut at the smallest size.
    for (const [name, device, text] of [
        ["390 px", PHONE, null],
        ["320 px", TINY, null],
        ["320 px, large text", TINY, "200%"],
        ["1440 px", { viewport: { width: 1440, height: 900 } }, null],
    ]) {
        const context = await browser.newContext(device);
        const page = await context.newPage();
        await answerAll(page);
        await page.route("**/lineup/matchup*", (route) => {
            const [, id] = /leagues\/(\d+)\//.exec(route.request().url());
            return route.fulfill({ json: sundayMatchup(SUNDAY[id]) });
        });
        await remember(page);
        await page.goto(`${url}#your-players`);
        await page.getByText(/^Counted \d of 4 leagues$/).waitFor({ timeout: WAIT });
        if (text !== null)
            await page.addStyleTag({ content: `html { font-size: ${text} !important; }` });
        await page.locator(".olp-row").first().waitFor({ timeout: WAIT });
        const seen = await page.evaluate(namesInView);
        if (name === "390 px") check(seen >= 7, `your players, ${name}: ${seen} names in view`);
        const faults = await page.evaluate(rowFaults);
        check(faults.length === 0, `your players, ${name}: whole rows (${faults})`);
        const found = await pageProblems(page, ".ots-frame", device);
        check(found.length === 0, `your players on a Sunday, ${name}: clean (${found})`);
        await context.close();
    }

    // Tablets and laptops (issue #2600): no page slides sideways and no word is split.
    for (const width of [768, 1024, 1180, 1440]) {
        const context = await browser.newContext({ viewport: { width, height: 900 } });
        const page = await context.newPage();
        await answerAll(page);
        await page.route("**/api/v1/nfl/schedule", (route) =>
            route.fulfill({ json: NFL_SCHEDULE }),
        );
        await remember(page);
        for (const [name, open] of [
            ["schedule", () => page.goto(new URL("/schedule/", url).href)],
            ["depth charts", () => page.goto(new URL("/teams/", url).href)],
            [
                "your players",
                async () => {
                    await page.goto(url);
                    await settled(page);
                    await page.getByRole("button", { name: "Your players" }).click();
                    await page.getByText(/^Counted \d of 4 leagues$/).waitFor({ timeout: WAIT });
                },
            ],
        ]) {
            await open();
            await page.getByRole("heading", { level: 1 }).first().waitFor({ timeout: WAIT });
            await page.waitForLoadState("networkidle");
            const found = await page.evaluate(wideOrSplit);
            check(found.length === 0, `${name} at ${width} px: fits the window (${found})`);
        }
        await context.close();
    }

    // The lists are down, so the last league has a card of its own: its reach ends with it.
    const down = await browser.newContext(PHONE);
    const lost = await down.newPage();
    await answerAll(lost);
    let broken = true;
    await lost.route("**/api/v1/**", (route) =>
        broken ? route.fulfill({ status: 503, body: "{}" }) : route.fallback(),
    );
    await remember(lost);
    await lost.goto(url);
    const again = lost.getByRole("button", { name: "Try again" });
    await again.waitFor({ timeout: WAIT });
    broken = false;
    await again.click({ timeout: WAIT });
    await settled(lost);
    check(true, "lists that were down: Try again can be tapped, and reads them");
    await down.close();
    check(askedYahoo.length === 0, "Yahoo switched off: nothing was asked about Yahoo");

    // Yahoo switched on for this person (issue #1466): its leagues are listed with the rest.
    const six = (page) =>
        page.getByText("5 of 6 leagues need something").waitFor({ timeout: WAIT });
    for (const colorScheme of ["dark", "light"])
        for (const [name, device] of [
            ["390 px", PHONE],
            ["320 px", SMALL_PHONE],
            ["1366 px", LAPTOP],
        ]) {
            const context = await browser.newContext({ ...device, colorScheme });
            const page = await context.newPage();
            await answerAll(page);
            await page.route("**/auth/me", (route) =>
                route.fulfill({
                    status: 200,
                    contentType: "application/json",
                    body: JSON.stringify({
                        google: true,
                        signedIn: true,
                        features: ["yahoo_leagues"],
                    }),
                }),
            );
            await remember(page);
            await page.goto(url);
            await six(page);
            check(
                (await page.locator(".ola-card").count()) === 6,
                `with Yahoo, ${name}, ${colorScheme}: six cards`,
            );
            check(
                (await page.getByText("Fantasy data provided by Yahoo Fantasy").count()) === 1,
                `with Yahoo, ${name}, ${colorScheme}: Yahoo is credited once`,
            );
            if (process.env.SHOTS)
                await page.screenshot({
                    path: `${process.env.SHOTS}/yahoo-${name.replace(" ", "")}-${colorScheme}.png`,
                    fullPage: true,
                });
            const found = await pageProblems(page, ".ots-frame", device);
            if (found.length > 0) console.log(found);
            check(
                found.length === 0,
                `with Yahoo, ${name}, ${colorScheme}: no layout or a11y problem`,
            );
            if (name === "390 px" && colorScheme === "dark") {
                await page.getByRole("button", { name: "Work League", exact: true }).click();
                await page
                    .getByRole("heading", { level: 1, name: "This week" })
                    .waitFor({ timeout: WAIT });
                const kept = await page.evaluate(() =>
                    globalThis.localStorage.getItem("ontheclock.league.yahoo.v1"),
                );
                check(
                    (kept ?? "").includes("471000090210"),
                    "with Yahoo: a tap opens the Yahoo league's own This week",
                );
            }
            await context.close();
        }
    check(
        askedYahoo.filter((path) => path.endsWith("/yahoo/leagues")).length >= 6,
        "with Yahoo: its list was asked for",
    );
} finally {
    await browser.close();
    server.close();
}
