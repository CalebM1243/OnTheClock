// The sizes between a phone held upright and a laptop: an iPad both ways up and a phone on
// its side, in one browser that is turned from one to the next. On each page: nothing wider
// than the screen, no two fields over each other, no bar that takes more than a fifth of
// the height, a low head on a phone on its side, and room between the bottom bar's words,
// also on a page zoomed in.
// It runs in WebKit too: Safari alone let the league's fields run over each other.
//
//   npm run build:dashboard && node tests/e2e/turned.e2e.mjs [page]
//
// Made-up leagues; nothing reaches the internet. Each page is loaded once.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import * as made from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const AT_ONCE = 4;
const SIZES = [
    [744, 1133],
    [1024, 1366],
    [1180, 820],
    [844, 390],
    [667, 375],
    [390, 844],
    [260, 443], // an iPhone page zoomed to 150% in Safari
];
/** Where the tabs end at the latest on a phone on its side, and the page begins. */
const LOW_HEAD = 160;
const ANSWERS = {
    "/lineup": made.lineupAdvice,
    "/waivers": made.waiverAdvice,
    "/power": made.powerRankings,
    "/trade-league": made.tradeLeague,
    "/trade-ideas": made.tradeIdeas,
};
/** An ESPN league last read days ago, for someone in two leagues: the fullest head. */
const OLD_READ = {
    name: "Lineup, an old ESPN read",
    path: "/league/#lineup/espn/111",
    act: (page) => page.getByRole("button", { name: "Back to All leagues" }).waitFor(),
    head: true,
    lowHead: LOW_HEAD + 30, // how old the read is takes a line or two more
    keep: { "ontheclock.league.count.v1": { n: 2, at: Date.now() } },
    leagues: [
        { leagueId: "111", season: 2027, readAt: new Date(Date.now() - 9 * 864e5).toISOString() },
    ],
};
const button = (name) => (page) => page.getByRole("button", { name, exact: true }).first().click();
const SCREENS = [
    { name: "Draft", path: "/" },
    { name: "Board, settings open", path: "/board/", act: button("Change") },
    { name: "Practice", path: "/practice/" },
    { name: "Dynasty", path: "/dynasty/" },
    { name: "Account", path: "/account/" },
    ...["This week", "Lineup", "Waivers", "Trades", "More"].map((name) => ({
        name,
        path: "/league/",
        act: button(name),
        head: true,
    })),
    OLD_READ,
].filter(({ name }) => process.argv[2] === undefined || name.includes(process.argv[2]));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000);

/** What is wrong with the page as it stands, in lines to print. */
function faults({ head, lowHead }) {
    const { innerWidth, innerHeight } = globalThis;
    const lines = [];
    const shown = (e) => e.checkVisibility({ visibilityProperty: true }) && e.offsetWidth > 1;
    const words = (e) => (e.labels?.[0]?.textContent ?? e.className).trim().slice(0, 24);
    const over = document.documentElement.scrollWidth - innerWidth;
    if (over > 0) lines.push(`the page is ${over} px too wide`);

    const fields = [...document.querySelectorAll("select, input, textarea")].filter(shown);
    const boxes = fields.map((e) => ({ name: words(e), box: e.getBoundingClientRect() }));
    for (const [i, a] of boxes.entries())
        for (const b of boxes.slice(i + 1))
            if (
                Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left) > 1 &&
                Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top) > 1
            )
                lines.push(`"${a.name}" and "${b.name}" run over each other`);

    for (const e of document.querySelectorAll("body *")) {
        if (!["fixed", "sticky"].includes(globalThis.getComputedStyle(e).position)) continue;
        const { width, height } = e.getBoundingClientRect();
        if (shown(e) && width > innerWidth / 2 && height > innerHeight / 5)
            lines.push(`${e.className} covers ${Math.round(height)} of ${innerHeight} px`);
    }

    const places = [...document.querySelectorAll(".ot-bar a")].filter(shown).map((a) => {
        const text = document.createRange();
        text.selectNodeContents(a);
        return { name: a.textContent.trim(), box: text.getBoundingClientRect() };
    });
    for (const [i, { name, box }] of places.entries())
        if (i > 0 && box.left - places[i - 1].box.right < 2)
            lines.push(`"${name}" touches the place before it in the bottom bar`);

    if (head && innerHeight < 451 && innerWidth > innerHeight) {
        const tabs = document.querySelector(".otl-tabs").getBoundingClientRect();
        // A narrow screen names the league on the header's button instead of the line.
        const league = [".otl-headpick", ".otl-bar-text > p"]
            .map((name) => document.querySelector(name)?.getBoundingClientRect())
            .find((box) => box !== undefined && box.width > 0) ?? { width: 0 };
        const line = document.querySelector(".ots-header").getBoundingClientRect().bottom;
        if (league.top < line && league.bottom > line)
            lines.push("the league hangs over the header");
        const back = document.querySelector(".otl-bar > .otl-back");
        if (back !== null && !shown(back)) lines.push("the way back to all leagues is hidden");
        if (league.width < 100) lines.push(`the league's name has ${Math.round(league.width)} px`);
        const end = Math.round(tabs.bottom + globalThis.scrollY);
        if (end > lowHead) lines.push(`the head of the page ends at ${end} px`);
    }
    return lines;
}

async function open(browser, base, screen) {
    const context = await browser.newContext({
        viewport: { width: SIZES[0][0], height: SIZES[0][1] },
        hasTouch: true,
        reducedMotion: "reduce",
    });
    context.setDefaultTimeout(WAIT);
    await context.addInitScript((more) => {
        const keep = (key, value) => globalThis.localStorage.setItem(key, JSON.stringify(value));
        keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
        keep("ontheclock.league.v1", { leagueId: "1180208371531350016", username: "someone" });
        for (const [key, value] of Object.entries(more)) keep(key, value);
    }, screen.keep ?? {});
    await context.route(/^https:\/\//, (route) => route.fulfill({ status: 404 }));
    await context.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: false, signedIn: false, email: null } }),
    );
    await context.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        if (screen.leagues && pathname.endsWith("/api/v1/espn/leagues"))
            return route.fulfill({ json: screen.leagues });
        const end = Object.keys(ANSWERS).find((one) => pathname.endsWith(one));
        return end === undefined
            ? route.fulfill({ status: 404, json: { detail: "Not in this test." } })
            : route.fulfill({ json: ANSWERS[end]() });
    });
    const page = await context.newPage();
    await page.goto(`${base}${screen.path}`);
    await page.locator(".ot-sitenav").first().waitFor();
    await page.waitForLoadState("networkidle");
    await screen.act?.(page);
    await page.waitForLoadState("networkidle");
    return page;
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${site.address().port}`;
try {
    const found = [];
    const queue = [...SCREENS];
    const work = async () => {
        for (let screen = queue.shift(); screen !== undefined; screen = queue.shift()) {
            const page = await open(browser, base, screen);
            for (const [width, height] of SIZES) {
                await page.setViewportSize({ width, height });
                await page.waitForTimeout(150);
                const lines = await page.evaluate(faults, {
                    head: screen.head === true,
                    lowHead: screen.lowHead ?? LOW_HEAD,
                });
                for (const line of lines)
                    found.push(`${screen.name} at ${width} x ${height}: ${line}`);
            }
            await page.context().close();
        }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, work));
    for (const line of found) console.error(line);
    check(found.length === 0, `${SCREENS.length} pages hold up while turned through seven sizes`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
    site.closeAllConnections();
}
