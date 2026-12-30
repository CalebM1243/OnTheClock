// The "Get ready" list on the Prep board, in Chromium at 390 px and 1366 px: from the first
// visit, through a practice and a printed sheet, to the day before the draft, with the
// draft spot and then the date moving on ESPN. The list opens from the tag in the league's
// row, which stays one row high.
//
//   npm run build:dashboard && node tests/e2e/get-ready.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here, and
// the page's clock is fixed (Date only) to the days of an August 2027 draft.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, layoutProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const LAPTOP = { viewport: { width: 1366, height: 768 } };
const DRAFT = Date.UTC(2027, 7, 28, 0, 0); // Sat 28 Aug, 7 PM Chicago
const MOVED = Date.UTC(2027, 7, 29, 0, 0);
const player = (n) => ({
    playerId: `sleeper:${n}`,
    name: `Player ${n}`,
    position: n % 2 ? "WR" : "RB",
    team: "KC",
    valueRank: n,
    value: 100 - n,
    tier: 1,
    adp: n,
    adpGap: 0,
    adpChange: 0,
    label: null,
    injury: null,
    points: 200 - n,
    valueRankOverall: n,
    note: null,
});
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: Array.from({ length: 14 }, (_, i) => player(i + 1)),
};
const league = (over) => ({
    leagueId: "111",
    name: "Sunday League",
    season: 2027,
    teams: 12,
    draftType: "snake",
    yourTeam: "Me",
    draftSlot: 5,
    scoring: "half",
    tePremium: 0,
    passTd: 4,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
    budget: null,
    draftDate: DRAFT,
    readAgeSeconds: 3600,
    drafted: false,
    ...over,
});

const state = { read: [league({})] };
/** When the server says a draft room was last read on this account (#1358). */
const NEVER = { espn: null, sleeper: null };
const readOn = (at) => ({ espn: { at, picks: 24 }, sleeper: null });
state.room = NEVER;
async function visit(browser, base, device, today, store) {
    const context = await browser.newContext({
        ...device,
        timezoneId: "America/Chicago",
        locale: "en-US",
    });
    const page = await context.newPage();
    await page.clock.setFixedTime(new Date(today));
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/board/notes")) return route.fulfill({ json: [] });
        if (url.includes("/board?")) return route.fulfill({ json: BOARD });
        if (url.endsWith("/account/draft-reading")) return route.fulfill({ json: state.room });
        if (url.endsWith("/practice/espn-leagues")) return route.fulfill({ json: state.read });
        return route.fulfill({ json: [] });
    });
    if (store !== undefined) {
        await page.addInitScript((saved) => {
            for (const [key, value] of Object.entries(saved)) {
                if (globalThis.localStorage.getItem(key) === null)
                    globalThis.localStorage.setItem(key, value);
            }
        }, store);
    }
    await page.goto(`${base}/board/`, { waitUntil: "load" });
    await page.locator(".otb-row").first().waitFor({ timeout: WAIT });
    await page.locator(".ots-todo").waitFor({ timeout: WAIT });
    return { context, page };
}

/** The league's row, closed: how high it is and what it says. */
const strip = (page) =>
    page.locator(".ots-league").evaluate((e) => ({
        height: Math.round(e.getBoundingClientRect().height),
        says: e.querySelector(".ots-league-line").textContent,
    }));
const isOpen = (page) => page.locator(".ots-ready").isVisible();

const rowTop = (page) =>
    page
        .locator(".otb-row")
        .first()
        .evaluate((e) => Math.round(e.getBoundingClientRect().top));
const text = (page) => page.locator(".ots-ready").innerText();
const keep = async (page) =>
    page.evaluate(() => Object.fromEntries(Object.entries(globalThis.localStorage)));

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["1366 px", LAPTOP],
    ]) {
        state.read = [league({})];
        state.room = NEVER;
        // First visit, 11 August: nothing printed, no practice.
        const first = await visit(browser, base, device, "2027-08-11T15:00:00Z");
        const row = await strip(first.page);
        check(
            row.height <= 60 && !/\d{6}/.test(row.says) && row.says.includes("Sunday League"),
            `${name}: one row names the league, ${row.height} px high (60 or less)`,
            row,
        );
        check(!(await isOpen(first.page)), `${name}: the list is closed on the first visit`);
        await first.page.getByRole("button", { name: "3 to do" }).click();
        const said = await text(first.page);
        check(
            /Your draft: Fri, Aug 27, 7:00 PM CDT/.test(said),
            `${name}: the draft date is shown in this time zone`,
            said,
        );
        check(
            /League read from ESPN today/.test(said) && /pick 5 of 12/.test(said),
            `${name}: the read and the spot are ticked`,
            said,
        );
        check(
            /No finished practice draft yet from pick 5/.test(said) &&
                /Cheat sheet not printed yet/.test(said),
            `${name}: practice and the sheet are to do`,
            said,
        );
        check(
            /No ESPN draft room read on your account yet/.test(said),
            `${name}: no draft room read yet is to do`,
            said,
        );
        check(
            (await layoutProblems(first.page, ".ots-ready", device.viewport.width)).length === 0,
            `${name}: nothing wider than the screen`,
        );
        const listBottom = await first.page
            .locator(".ots-ready")
            .evaluate((e) => Math.round(e.getBoundingClientRect().bottom));
        // Above the phone's tab bar (776 of 844 px), with the row for making a list (#2779)
        // in it, and on the Board under the views (#3093).
        check(
            listBottom <= device.viewport.height * 0.9,
            `${name}: the list ends at ${listBottom} px, within the first screen`,
        );
        if (process.env.OTC_SHOTS)
            await first.page.screenshot({
                path: `${process.env.OTC_SHOTS}/first-${device.viewport.width}.png`,
            });
        const store = await keep(first.page);
        await first.context.close();

        // Practiced and printed (what the Practice and Sheet pages keep when they finish).
        const ready = JSON.parse(store["ontheclock.ready.v1"]);
        ready.practiced = { "espn:111": Date.UTC(2027, 7, 24, 15) };
        ready.printed = {
            "espn:111": {
                at: Date.UTC(2027, 7, 24, 16),
                spot: 5,
                teams: 12,
                scoring: "half",
                dateMs: DRAFT,
                auction: false,
                lineup: "1qb",
            },
        };
        const done = { ...store, "ontheclock.ready.v1": JSON.stringify(ready) };

        // The day before, 26 August: everything done, the list is one line.
        state.room = readOn("2027-08-24T15:00:00Z");
        const day = await visit(browser, base, device, "2027-08-26T15:00:00Z", done);
        await day.page.getByRole("button", { name: /All set/ }).waitFor({ timeout: WAIT });
        check(!(await isOpen(day.page)), `${name}: the list is closed when all is done`);
        const folded = await rowTop(day.page);
        if (process.env.OTC_SHOTS)
            await day.page.screenshot({
                path: `${process.env.OTC_SHOTS}/done-${device.viewport.width}.png`,
            });
        await day.page.getByRole("button", { name: /All set/ }).click();
        check(
            /Cheat sheet printed/.test(await text(day.page)),
            `${name}: it opens to the whole list`,
        );
        await day.context.close();

        check(folded < 620, `${name}: the first player starts at ${folded} px`);

        // ESPN moves the draft spot to 10 and the date by a day: the sheet is out of date.
        state.read = [league({ draftSlot: 10, draftDate: MOVED })];
        const moved = await visit(browser, base, device, "2027-08-26T15:00:00Z", done);
        await moved.page.getByRole("button", { name: "1 to do" }).click();
        await moved.page
            .getByText(/Changed since you printed your cheat sheet/)
            .waitFor({ timeout: WAIT });
        const after = await text(moved.page);
        check(
            /draft spot was 5, now 10/.test(after) &&
                /draft date was Fri, Aug 27, 7:00 PM CDT, now Sat, Aug 28, 7:00 PM CDT/.test(after),
            `${name}: the changes since the sheet are named`,
            after,
        );
        check(
            await moved.page.getByRole("link", { name: "Print again" }).isVisible(),
            `${name}: it offers to print again`,
        );
        if (process.env.OTC_SHOTS)
            await moved.page.screenshot({
                path: `${process.env.OTC_SHOTS}/moved-${device.viewport.width}.png`,
            });
        await moved.context.close();

        // Once ESPN says the draft has started the list is gone.
        state.read = [league({ drafted: true })];
        const gone = await browser.newContext({ ...device, timezoneId: "America/Chicago" });
        const gp = await gone.newPage();
        await gp.route("**/api/v1/**", (route) => {
            const url = route.request().url();
            if (url.includes("/board?")) return route.fulfill({ json: BOARD });
            if (url.endsWith("/practice/espn-leagues")) return route.fulfill({ json: state.read });
            return route.fulfill({ json: [] });
        });
        await gp.addInitScript((saved) => {
            for (const [k, v] of Object.entries(saved)) globalThis.localStorage.setItem(k, v);
        }, done);
        await gp.goto(`${base}/board/`, { waitUntil: "load" });
        await gp.locator(".otb-row").first().waitFor({ timeout: WAIT });
        await gp.waitForTimeout(300);
        check(
            (await gp.locator(".ots-todo").count()) === 0,
            `${name}: a league that has drafted has no list`,
        );
        await gone.close();

        // No date set on ESPN.
        state.read = [league({ draftDate: null })];
        const none = await visit(browser, base, device, "2027-08-26T15:00:00Z", {
            ...done,
            "ontheclock.ready.v1": JSON.stringify({ ...ready, facts: {} }),
        });
        await none.page.locator(".ots-todo").click();
        check(/No date set on ESPN yet/.test(await text(none.page)), `${name}: no date says so`);
        await none.context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
