// Nothing on a phone's page crowds or covers its neighbor: things to tap keep 8 px apart,
// words keep off buttons, buttons side by side are one height, and the bar at the bottom
// covers nothing for good (crowding.mjs measures it). Every page of the site and of the
// League page, closed, with its folds open and with the site menu open, on the narrowest
// phone and on a common one.
//
//   npm run build:dashboard && npm run build:demo && node tests/e2e/crowding.e2e.mjs [page]
//
// `page` picks some while working on a fault ("Lineup"). Nothing reaches the internet: the
// builds are served from 127.0.0.1 and every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { crowdProblems, endProblems } from "./crowding.mjs";
import * as made from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const AT_ONCE = 4;
const PHONES = {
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

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function phone(browser, settings) {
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
            ? json(route, { detail: "Not in this test." }, 404)
            : json(route, ANSWERS[end]());
    });
    return context;
}

/** Waits until the page's words have stood still for a moment. */
async function settled(page) {
    let last = "";
    for (let i = 0; i < 60; i += 1) {
        await page.waitForTimeout(80);
        const now = await page.evaluate(() => document.body.innerText);
        if (now.trim() !== "" && now === last && !/…\s*$/.test(now)) return;
        last = now;
    }
}

const openFolds = (page) =>
    page.evaluate(() => {
        for (const fold of document.querySelectorAll("details:not(.site-fold)")) fold.open = true;
    });

/** Opens the site menu: a button, or a fold on the pages without a script. */
async function openMenu(page) {
    await page.evaluate(() => {
        for (const fold of document.querySelectorAll("details")) fold.open = false;
    });
    await page.locator(".ot-sitenav-btn, .site-fold summary").first().click();
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const demo = await serve(join(root, "dist/demo"));
const address = (server) => `http://127.0.0.1:${server.address().port}`;

/** One screen: its name, its address, and what to press to get to it. */
const press = (names) => async (page) => {
    for (const name of names) {
        await page.getByRole("button", { name, exact: true }).first().click();
        // Off what was clicked: a tile left under the pointer is measured with its hover
        // background, which is not how the screen is seen.
        await page.mouse.move(0, 0);
        await settled(page);
    }
};
const screens = [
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
].filter(({ name }) => process.argv[2] === undefined || name.includes(process.argv[2]));

/** What crowds on one screen, in each of its states. */
async function problemsOf(context, { url, act, panel }) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    try {
        await page.goto(url);
        await settled(page);
        await act?.(page);
        const lines = await crowdProblems(page);
        lines.push(...(await endProblems(page)));
        await openFolds(page);
        lines.push(...(await crowdProblems(page)).map((line) => `folds open: ${line}`));
        if (panel !== true) {
            await openMenu(page);
            lines.push(...(await crowdProblems(page)).map((line) => `menu open: ${line}`));
        }
        return [...new Set(lines)];
    } finally {
        await page.close();
    }
}

try {
    // It finds what it is for: a caption right over a button, and two buttons that touch.
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    await page.setContent(
        `<p style="margin:0;font:16px/16px Arial">Colors</p>
         <button style="height:44px;border:1px solid">Light</button><a href="#"
         style="display:inline-block;height:44px;margin-left:3px;border:1px solid">Dark side</a>`,
    );
    const seeded = await crowdProblems(page);
    check(
        ["crowded", "tight"].every((kind) => seeded.some((line) => line.startsWith(kind))),
        `the check finds seeded faults (${seeded.length})`,
    );
    await context.close();

    const faults = [];
    for (const [width, settings] of Object.entries(PHONES)) {
        const each = await phone(browser, settings);
        const queue = [...screens];
        const work = async () => {
            for (let screen = queue.shift(); screen !== undefined; screen = queue.shift()) {
                const lines = await problemsOf(each, screen).catch((error) => [
                    `did not open: ${error.message.split("\n")[0]}`,
                ]);
                for (const line of lines) faults.push(`${width}, ${screen.name}: ${line}`);
            }
        };
        await Promise.all(Array.from({ length: AT_ONCE }, work));
        await each.close();
    }
    for (const fault of faults) console.error(fault);
    check(faults.length === 0, `nothing crowds on ${screens.length} screens at two widths`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
    demo.close();
}
