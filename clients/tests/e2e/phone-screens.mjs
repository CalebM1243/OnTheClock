// The screens the phone checks walk: every page of the site and of the League page, and the
// live draft's panel, with made-up answers. Used by crowding.e2e.mjs and large-text.e2e.mjs.
// Nothing reaches the internet: every request the pages make is answered here.
import * as made from "./league-fixture.mjs";

export const PHONES = {
    "320 px": { viewport: { width: 320, height: 568 }, hasTouch: true, isMobile: true },
    "390 px": { viewport: { width: 390, height: 664 }, hasTouch: true, isMobile: true },
};
const PAGES = [
    "/",
    "/board/",
    "/practice/",
    "/keepers/",
    "/scouting/",
    "/cheatsheet/",
    "/stats/",
    "/strategies/",
    "/rewind/",
    "/dynasty/",
    "/account/",
    "/guide/",
    "/privacy/",
    "/terms/",
];
const TABS = ["This week", "Lineup", "Waivers", "Trades", "More"];
const MORE = [
    "Playoff odds",
    "Power rankings",
    "Luck",
    "Rivalries",
    "Trades and pickups",
    "What if",
    "Lineup regret",
    "Season recap",
    "Managers",
    "Draft vs reality",
];
/** The live draft's panel, from the demo. */
const DRAFT = ["mine", "waiting", "auction", "nominate", "lost", "report"];

const ANSWERS = {
    "/lineup": made.lineupAdvice,
    "/lineup/matchup": made.bothLineups,
    "/waivers": made.waiverAdvice,
    "/power": made.powerRankings,
    "/rivalries": made.rivalries,
    "/playoff-odds": made.playoffOdds,
    "/trade-league": made.tradeLeague,
    "/trade-ideas": made.tradeIdeas,
    "/draft-report": made.draftReport,
    "/transactions": made.transactionsCard,
};

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** A phone with a key and a league saved. */
export async function phone(browser, settings) {
    const context = await browser.newContext({ ...settings, reducedMotion: "reduce" });
    await context.addInitScript(() => {
        const { localStorage } = globalThis;
        localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        localStorage.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
        );
    });
    await context.route(/^https:\/\//, (route) => route.fulfill({ status: 404 }));
    await context.route("**/auth/me", (route) =>
        json(route, { google: false, signedIn: false, email: null }),
    );
    await context.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        const end = Object.keys(ANSWERS).find((one) => pathname.endsWith(one));
        return end === undefined
            ? json(route, { detail: "Not in this test." }, 503)
            : json(route, ANSWERS[end]());
    });
    return context;
}

/** Waits until the page's words have stood still for a moment. */
export async function settled(page) {
    let last = "";
    for (let i = 0; i < 60; i += 1) {
        await page.waitForTimeout(80);
        const now = await page.evaluate(() => document.body.innerText);
        if (now.trim() !== "" && now === last && !/…\s*$/.test(now)) return;
        last = now;
    }
}

export const openFolds = (page) =>
    page.evaluate(() => {
        for (const fold of document.querySelectorAll("details:not(.site-fold)")) fold.open = true;
    });

const address = (server) => `http://127.0.0.1:${server.address().port}`;

/** Presses the buttons of these names, one after the other. */
const press = (names) => async (page) => {
    for (const name of names) {
        await page.getByRole("button", { name, exact: true }).first().click();
        await settled(page);
    }
};

/** Every screen of the two servers: its name, its address, and what to press to get to it.
 * `only` picks some by name. */
export const screensOf = (site, demo, only) =>
    [
        ...PAGES.map((path) => ({ name: path, url: `${address(site)}${path}` })),
        ...TABS.map((tab) => ({ name: tab, url: `${address(site)}/league/`, act: press([tab]) })),
        {
            name: "Both lineups",
            url: `${address(site)}/league/`,
            act: press(["Lineup", "See both lineups"]),
        },
        ...MORE.map((name) => ({
            name,
            url: `${address(site)}/league/`,
            act: press(["More", name]),
        })),
        ...DRAFT.map((state) => ({
            name: `draft: ${state}`,
            url: `${address(demo)}/index.html?state=${state}&frozen=1`,
            panel: true,
        })),
    ].filter(({ name }) => only === undefined || name.includes(only));
