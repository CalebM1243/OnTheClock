// The "Get ready" list on the Prep board, in Chromium at 390 px and 1366 px: from the first
// visit, through a practice and a printed sheet, to the day before the draft, with the
// draft spot and then the date moving on ESPN. Once everything is done the list is one line
// and the board starts where it did without a list.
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
    await page.locator(".ots-ready").waitFor({ timeout: WAIT });
    return { context, page };
}

async function first_summary(browser, base, device) {
    const v = await visit(browser, base, device, "2027-08-11T15:00:00Z");
    const display = await v.page
        .locator(".ots-ready summary")
        .evaluate((e) => globalThis.getComputedStyle(e).display);
    await v.context.close();
    return display;
}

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
        const open = await first.page.locator(".ots-ready").evaluate((e) => e.open);
        const phone = device === PHONE;
        check(
            open !== phone,
            `${name}: the list is ${phone ? "one line" : "open"} on the first visit`,
        );
        if (phone) await first.page.locator(".ots-ready summary").click();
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
            /No ESPN draft room read on this computer yet/.test(said),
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
        check(
            listBottom <= device.viewport.height * 0.75,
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
        await day.page.getByText(/All set/).waitFor({ timeout: WAIT });
        check(
            !(await day.page.locator(".ots-ready").evaluate((e) => e.open)),
            `${name}: the list is one line when all is done`,
        );
        check(/All set/.test(await text(day.page)), `${name}: it says all set`);
        const folded = await rowTop(day.page);
        const line = await day.page
            .locator(".ots-ready")
            .evaluate((e) => Math.round(e.getBoundingClientRect().height));
        check(line <= 90, `${name}: the folded list is ${line} px high (90 or less)`);
        if (process.env.OTC_SHOTS)
            await day.page.screenshot({
                path: `${process.env.OTC_SHOTS}/done-${device.viewport.width}.png`,
            });
        await day.page.locator(".ots-ready summary").click();
        check(
            /Cheat sheet printed/.test(await text(day.page)),
            `${name}: it opens to the whole list`,
        );
        await day.context.close();

        // Without the list the board would start higher by the folded list's height.
        check(folded > 0, `${name}: the board starts at ${folded} px below the folded list`);

        // ESPN moves the draft spot to 10 and the date by a day: the sheet is out of date.
        state.read = [league({ draftSlot: 10, draftDate: MOVED })];
        const moved = await visit(browser, base, device, "2027-08-26T15:00:00Z", done);
        await moved.page
            .getByText(/Changed since you printed the sheet/)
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
        check(
            await moved.page.locator(".ots-ready").evaluate((e) => e.open),
            `${name}: the list opens again`,
        );
        if (process.env.OTC_SHOTS)
            await moved.page.screenshot({
                path: `${process.env.OTC_SHOTS}/moved-${device.viewport.width}.png`,
            });
        await moved.context.close();

        // The line has an arrow: a summary that is a flex box has none.
        const shown = await first_summary(browser, base, device);
        check(shown === "list-item", `${name}: the folded line keeps its arrow (display ${shown})`);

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
            (await gp.locator(".ots-ready").count()) === 0,
            `${name}: a league that has drafted has no list`,
        );
        await gone.close();

        // No date set on ESPN.
        state.read = [league({ draftDate: null })];
        const none = await visit(browser, base, device, "2027-08-26T15:00:00Z", {
            ...done,
            "ontheclock.ready.v1": JSON.stringify({ ...ready, facts: {} }),
        });
        // Said only once ESPN has been read (#1128), so wait for that read.
        await none.page.getByText("No date set on ESPN yet").waitFor({ timeout: WAIT });
        check(/No date set on ESPN yet/.test(await text(none.page)), `${name}: no date says so`);
        await none.context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
