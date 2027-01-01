// What a page shows before its own code has arrived is the page itself: its header, title and
// tabs, in the very place the running app puts them, so nothing moves when it takes over
// (src/site/first-screen.tsx). Each page is looked at twice: with its scripts held back, and
// running.
//
//   npm run build:dashboard && node tests/e2e/first-screen.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { DESKTOP, PHONE, WAIT, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
// Your scoring draws a card from the saved settings above its wait, which the build can't know.
// Strategies, Handcuffs and the guillotine page are not here: they come drawn whole (site/drawn.ts).
const PAGES = [
    "/",
    "/league/",
    "/board/",
    "/cheatsheet/",
    "/keepers/",
    "/scouting/",
    "/practice/",
    "/stats/",
    "/rewind/",
    "/dynasty/",
    "/account/",
    "/problem/",
    "/extension/",
    "/streamers/",
    "/leaders/",
    "/standings/",
    "/corrections/",
    "/roles/",
    "/touchdowns/",
    "/outlook/",
    "/hindsight/",
    "/schedule/",
    "/teams/",
    "/today/",
    "/player-stats/",
    "/injuries/",
    "/trending/",
    "/rankings/",
];
/** Their own choices (which news, which ranking) stand over the list from the start and the
 * first screen doesn't draw them: only the shapes make way, not the header, title or bar. */
const OWN_CHOICES = ["/today/", "/rankings/"];
const SLACK = 2;
const LEAGUE = JSON.stringify({ leagueId: "1190000000000000101", username: "me", name: "Lambs" });

/** The same league, filled in on a prep page before: its line is there from the start. */
const SETUP = JSON.stringify({
    source: { kind: "sleeper", id: "1190000000000000101" },
    platform: "sleeper",
    teams: 12,
    scoring: "ppr",
    scoringChecked: true,
    settingsRead: true,
    formatRead: true,
    slot: 3,
});

/** Its draft is over, so the Board has no "Get ready" card, which only the league's date tells. */
const READY = JSON.stringify({
    facts: { "sleeper:1190000000000000101": { dateMs: null, readAt: null, drafted: true } },
});

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** Where the parts every page has stand, and what they say. */
function look() {
    const at = (selector) => {
        const one = [...document.querySelectorAll(`#app :is(${selector})`)].find(
            (found) => found.getClientRects().length > 0,
        );
        if (one === undefined) return null;
        const { x, y, width, height } = one.getBoundingClientRect();
        // The first screen holds the season's tabs and the winter's: only those shown count.
        const shown = [...one.children].filter((part) => part.getClientRects().length > 0);
        const words = selector === ".otl-tabs" ? shown : [one];
        const text = words.map((part) => part.textContent.trim()).join(" ");
        // A title the header already says is there only to be heard: it has no place to keep.
        return width <= 1 ? { text } : { text, x, y, width, height };
    };
    return {
        header: at(".ots-header"),
        title: at("h1"),
        line: at(".ots-title-line, .ots-lede"),
        tabs: at(".otl-tabs"),
        bar: at(".ot-bar"),
        league: at(".ots-league"),
        shapes: at(".ots-skel"),
        links: at(".ots-pages"),
    };
}

/** Grey shapes stand where the page's own will, but say something else, or make way for it. */
const SHAPES = ["league", "shapes"];

/** Pages looked at a second time, as someone in several leagues: their list, and a tab of one. */
const SEVERAL = ["/league/", "/league/#lineup"];

/** What this device keeps of a league whose season is over: its row of tabs is the winter's. */
const WINTER = {
    "ontheclock.league.over.v1": JSON.stringify(["sleeper:1190000000000000101:"]),
    "ontheclock.league.row.v1": "recap standings league-history",
    "ontheclock.league.rows.v1": JSON.stringify({
        "sleeper:1190000000000000101:": "recap standings league-history",
    }),
};

async function open(browser, base, path, settings, held, { several, kept = {} }) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT / 3);
    // A summer's day: while a season is on, the prep pages add a line about this week
    // (DraftsOnly.tsx) that a page drawn at the build can't know of.
    await page.clock.setFixedTime(new Date("2027-07-20T12:00:00Z"));
    const wrong = [];
    page.on("pageerror", (error) => wrong.push(`page error: ${error.message}`));
    page.on("console", (line) => {
        if (/Content Security Policy/i.test(line.text())) wrong.push(line.text());
    });
    await page.addInitScript(
        ([league, setup, ready, count, more]) => {
            for (const [name, value] of Object.entries(more))
                globalThis.localStorage.setItem(name, value);
            const key = { token: "e2e-token-0123456789", draftId: null, slots: {} };
            globalThis.localStorage.setItem("ontheclock.dashboard.v1", JSON.stringify(key));
            globalThis.localStorage.setItem("ontheclock.league.v1", league);
            globalThis.localStorage.setItem("ontheclock.setup.v1", setup);
            globalThis.localStorage.setItem("ontheclock.ready.v1", ready);
            if (count > 1)
                globalThis.localStorage.setItem(
                    "ontheclock.league.count.v1",
                    JSON.stringify({ n: count, at: Date.parse("2027-07-20T11:00:00Z") }),
                );
        },
        [LEAGUE, SETUP, READY, several ? 3 : 1, kept],
    );
    if (held) await page.route("**/assets/*.js", () => undefined);
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: false, signedIn: false, email: null } }),
    );
    // Never answered: the page stays at its first wait, as the first screen shows it.
    await page.route("**/api/**", () => undefined);
    await page.goto(`${base}${path}`, { waitUntil: "commit" });
    if (held) await page.locator("#app .ots-header").first().waitFor({ state: "attached" });
    else await page.waitForFunction(() => document.querySelector("#app [data-boot]") === null);
    if (!held) await page.locator("#app .ots-header").waitFor();
    await page.evaluate(() => document.fonts.ready);
    const found = await page.evaluate(look);
    await page.close();
    return { found, wrong };
}

async function problemsOf(browser, base, path, [device, settings], as = {}) {
    const [first, app] = await Promise.all([
        open(browser, base, path, settings, true, as),
        open(browser, base, path, settings, false, as),
    ]);
    const problems = [...first.wrong, ...app.wrong];
    if (first.found.header === null) problems.push("no header before the code arrives");
    for (const part of ["header", "title", "line", "tabs", "bar", "links", ...SHAPES]) {
        const was = first.found[part];
        const is = app.found[part];
        if (part === "shapes" && OWN_CHOICES.includes(path)) continue;
        if (was === null || is === null) {
            // A page may say its title only once it knows more; it may not take one back.
            if (was !== null && !SHAPES.includes(part))
                problems.push(`${part} "${was.text}" goes when the page starts`);
            continue;
        }
        if (part !== "header" && !SHAPES.includes(part) && was.text !== is.text)
            problems.push(`${part} says "${was.text}", then "${is.text}"`);
        for (const side of ["x", "y", "height"])
            if (side in was !== side in is) problems.push(`${part} is drawn only once`);
            else if (Math.abs(was[side] - is[side]) > SLACK)
                problems.push(
                    `${part} moves: ${side} ${was[side].toFixed(1)} then ${is[side].toFixed(1)}`,
                );
    }
    const who = `${device}${as.several ? ", several leagues" : ""}${as.kept ? ", winter" : ""}`;
    return problems.map((problem) => `${path} (${who}): ${problem}`);
}

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
const problems = [];
try {
    for (const device of [
        ["phone", PHONE],
        ["desktop", DESKTOP],
    ])
        for (const [path, as] of [
            ...PAGES.map((page) => [page, {}]),
            ...SEVERAL.map((page) => [page, { several: true }]),
            ["/league/", { kept: WINTER }],
        ])
            problems.push(
                ...(await problemsOf(browser, base, path, device, as).catch((error) => [
                    `${path} (${device[0]}): ${error.message.split("\n")[0]}`,
                ])),
            );
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
for (const problem of problems) console.error(`✗ ${problem}`);
if (problems.length > 0) process.exit(1);
console.log(
    `✓ ${PAGES.length} pages keep their header, title and tabs in place, phone and desktop`,
);
