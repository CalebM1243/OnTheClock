// One ESPN league, one draft spot (issue #993): the Board, Cheat sheet, Keepers and
// Scouting pages show the same league line for the one league the extension read, on a
// phone and a laptop, before and after ESPN's draft order changes.
//
//   npm run build:dashboard && node tests/e2e/espn-spot.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const LAPTOP = { viewport: { width: 1366, height: 768 } };

const verify = (ok, what, detail) => {
    if (!ok) console.log(`details: ${JSON.stringify(detail)}`);
    check(ok, what);
};

const root = fileURLToPath(new URL("../..", import.meta.url));
const PAGES = ["board", "cheatsheet", "keepers", "scouting"];

const state = { spot: 5, order: true };
const kept = {
    leagueId: "424242",
    season: 2027,
    readAt: "2027-08-11T12:00:00Z",
    teams: 12,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
    guillotine: false,
    seasonOver: false,
};
const practice = () => ({
    leagueId: "424242",
    name: "Sunday League",
    season: 2027,
    teams: 12,
    draftType: "snake",
    yourTeam: "Me",
    draftSlot: state.order ? state.spot : null,
    scoring: "half",
    tePremium: 0,
    passTd: 4,
    slots: kept.slots,
    budget: null,
});

// A made-up four-team sheet: only what the page needs to draw it.
const SHEET = {
    snapshot: {
        version: 1,
        picksMade: 0,
        context: {
            season: "2027",
            settings: { teams: 4, rounds: 4, draftType: "snake", reversalRound: 0 },
            slotToManagerId: { 1: "m1", 2: "m2", 3: "m3", 4: "m4" },
            tradedPicks: [],
            managers: [{ platformId: "m1", teamName: "Alpha", displayName: "a" }],
            roster: { slots: { QB: 1, RB: 2, WR: 2, TE: 1 }, positionLimits: {} },
        },
    },
    advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
    availability: null,
    noOddsBecause: null,
    board: [],
};

const lineOf = async (tab, wanted) => {
    const line = tab.locator(".ots-league-line").first();
    await line.waitFor({ timeout: WAIT });
    await tab.waitForFunction(
        (text) => document.querySelector(".ots-league-line")?.textContent?.includes(text),
        wanted,
        { timeout: WAIT },
    );
    return (await line.innerText()).replace(/\s+/g, " ");
};

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const [label, device] of [
        ["390 px", PHONE],
        ["1366 px", LAPTOP],
    ]) {
        // One browser, every page in turn: the first visit uses the only ESPN league.
        const context = await browser.newContext(device);
        const tab = await context.newPage();
        await tab.route("**/api/v1/**", (route) => {
            const url = route.request().url();
            if (url.endsWith("/api/v1/espn/leagues")) return route.fulfill({ json: [kept] });
            if (url.endsWith("/api/v1/practice/espn-leagues")) {
                return route.fulfill({ json: [practice()] });
            }
            if (url.endsWith("/api/v1/sheet")) return route.fulfill({ json: SHEET });
            return route.fulfill({ json: [] });
        });
        state.spot = 5;
        state.order = true;
        const lines = [];
        for (const page of PAGES) {
            await tab.goto(`${base}/${page}/`, { waitUntil: "load" });
            lines.push(await lineOf(tab, "pick 5"));
        }
        verify(
            lines.every(
                (l) =>
                    l.includes("Sunday League") && l.includes("12 teams") && l.includes("half PPR"),
            ),
            `${label}: every page names the ESPN league, 12 teams, half PPR`,
            lines,
        );
        verify(
            lines.every((l) => l.includes("pick 5")),
            `${label}: every page shows draft spot 5`,
            lines,
        );
        // The practice page offers the same league with the same size.
        await tab.goto(`${base}/practice/`, { waitUntil: "load" });
        // (The league chosen above is "Your league" here, and it is the one practiced in.)
        const offered = await tab
            .getByText(/ESPN league Sunday League \(12 teams/)
            .first()
            .waitFor({ state: "attached", timeout: WAIT })
            .then(() => true)
            .catch(() => false);
        verify(offered, `${label}: the practice page practices in the same league, 12 teams`);
        // ESPN moves the person to pick 10: the next page opened says so once and uses it.
        state.spot = 10;
        await tab.goto(`${base}/cheatsheet/`, { waitUntil: "load" });
        const moved = await lineOf(tab, "pick 10");
        verify(moved.includes("pick 10"), `${label}: the cheat sheet now shows pick 10`, moved);
        const said = await tab.getByText("Your draft spot changed on ESPN: was 5, now 10.").count();
        verify(said === 1, `${label}: it says the spot changed, once`, said);
        await tab.goto(`${base}/board/`, { waitUntil: "load" });
        const board = await lineOf(tab, "pick 10");
        verify(board.includes("pick 10"), `${label}: the board agrees on pick 10`, board);
        verify(
            (await tab.getByText("draft spot changed on ESPN").count()) === 0,
            `${label}: and does not say it again`,
        );
        // No order set yet: no spot is shown anywhere, and the sheet says so before it is made.
        state.order = false;
        await context.clearCookies();
        await tab.evaluate(() => globalThis.localStorage.clear());
        await tab.goto(`${base}/cheatsheet/`, { waitUntil: "load" });
        const none = await lineOf(tab, "Sunday League");
        verify(!none.includes("pick "), `${label}: no draft order on ESPN shows no spot`, none);
        // The row's tag opens the list, which leads to the box for it.
        await tab.getByRole("button", { name: /to do$/ }).click();
        await tab.getByText(/hasn't set the draft order yet/).waitFor({ timeout: WAIT });
        await tab.getByRole("button", { name: "Set it" }).click();
        // The form's code comes in when it is first opened.
        const atField = tab.waitForFunction(
            () =>
                globalThis.document.activeElement?.closest("label")?.textContent?.trim() ===
                "Your draft spot",
            null,
            { timeout: WAIT },
        );
        verify(
            await atField.then(
                () => true,
                () => false,
            ),
            `${label}: "Set it" goes to the draft spot's box`,
        );
        await tab.getByRole("button", { name: "Done" }).click();
        // The sheet asks for it above the button, "Not set yet" chosen.
        await tab.getByRole("combobox", { name: "Draft spot" }).waitFor({ timeout: WAIT });
        verify(true, `${label}: the sheet asks for the draft spot above the button`);
        // Made anyway, the sheet says which pick it shows and offers the list again.
        await tab.getByRole("button", { name: "Make my sheet" }).click();
        await tab.getByText("Shown for the 1st pick.").waitFor({ timeout: WAIT });
        await tab.getByRole("combobox", { name: "Choose your spot" }).waitFor({ timeout: WAIT });
        verify(true, `${label}: the sheet says it is shown for the 1st pick`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
