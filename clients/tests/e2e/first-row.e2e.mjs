// What to do comes before where to do it (#1527). On a 390 x 664 phone the first row of
// "This week" shows its name and its points when the page opens, before the games and during
// them. The "Open Sleeper" button stays in view on This week, Lineup and Waivers once the
// first row is read, never over that row, until it rests under the last one.
//
//   npm run build:dashboard && node tests/e2e/first-row.e2e.mjs
//
// Made-up league; nothing reaches the internet. Every wait has a limit, and the whole run is
// stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, check, serve } from "./audit.mjs";
import { followedPlayers, freePlayers, lineupAdvice, waiverAdvice } from "./league-fixture.mjs";
import { consolationLineup, sawThisMorning } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const PHONE = { viewport: { width: 390, height: 664 }, hasTouch: true, isMobile: true };
const TINY = { viewport: { width: 320, height: 568 }, hasTouch: true, isMobile: true };

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);

/** The page opens signed in, with its league chosen. */
const remember = (page) =>
    page.addInitScript(() => {
        const store = globalThis.localStorage;
        const keep = (key, value) => store.setItem(key, JSON.stringify(value));
        keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
        keep("ontheclock.league.v1", { leagueId: "900000000000000001", username: "someone" });
    });

async function open(settings, live, tab) {
    const page = await browser.newPage({ ...settings, serviceWorkers: "block" });
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/followed")) return route.fulfill({ json: followedPlayers() });
        const answer = path.endsWith("/lineup")
            ? // Names of everyday length: the longest ones may take the first job further down.
              // Read today: projections some days old take a line of their own over the row.
              {
                  ...lineupAdvice(),
                  projectionsAt: new Date().toISOString(),
                  ...(live && { live: lineupAdvice(true).live }),
              }
            : path.endsWith("/waivers")
              ? // The first row is a lineup change, which has points to show.
                { ...waiverAdvice(), irReturns: [] }
              : null;
        return route.fulfill({
            status: answer === null ? 503 : 200,
            contentType: "application/json",
            body: JSON.stringify(answer ?? { detail: "Not found" }),
        });
    });
    await remember(page);
    await page.goto(`${base}/league/`);
    if (tab !== "This week")
        await page
            .getByRole("group", { name: "Section" })
            .getByRole("button", { name: tab, exact: true })
            .click();
    await page.locator(".otl-go").waitFor();
    // Both answers are in: the matchup comes with one, the pickups with the other.
    if (tab === "This week") {
        await page.locator(".otl-match").waitFor();
        await page.locator(".otl-group", { hasText: "Pickups" }).waitFor();
    }
    // Lineup's later parts come with other answers and scripts of their own: nothing may
    // still be on its way when the page's height is measured.
    await page.waitForLoadState("networkidle");
    await settle(page);
    return page;
}

/** Two frames: one for the layout, one for what watches it to answer. */
const settle = (page) =>
    page.evaluate(
        () =>
            new Promise((done) =>
                globalThis.requestAnimationFrame(() =>
                    globalThis.requestAnimationFrame(() => setTimeout(done, 30)),
                ),
            ),
    );

/** Where the first row, the last one and the button are, and where the bottom bar starts. */
const places = (page) =>
    page.evaluate(() => {
        const go = document.querySelector(".otl-go");
        const box = (element) => {
            const { top, bottom, height } = element.getBoundingClientRect();
            return { top, bottom, height };
        };
        const rows = [
            ...go.parentElement.querySelectorAll(
                ".otl-jobs:not(.otl-alert-list) > li, .otl-swaps > li",
            ),
        ].filter((row) => row.compareDocumentPosition(go) & 4);
        const words = [...rows[0].querySelectorAll(".otl-job-title, .otl-job-pts")];
        return {
            first: box(rows[0]),
            last: box(rows.at(-1)),
            words: words.map((word) => ({ text: word.textContent, ...box(word) })),
            go: box(go),
            sticks: globalThis.getComputedStyle(go).position === "sticky",
            // The bottom bar, where the page has one.
            bar:
                document.querySelector(".ot-bar")?.getBoundingClientRect().top ??
                globalThis.innerHeight,
            tall: document.documentElement.scrollHeight,
            y: globalThis.scrollY,
        };
    });

/** Down the page a little at a time: what is wrong at each place. */
async function readDown(page) {
    const wrong = [];
    const start = await places(page);
    const until = start.go.bottom + start.y;
    for (let y = 0; y < until; y += 60) {
        await page.evaluate((to) => globalThis.scrollTo(0, to), y);
        await settle(page);
        const at = await places(page);
        const over = Math.min(at.first.bottom, at.go.bottom) - Math.max(at.first.top, at.go.top);
        if (over > 1) wrong.push(`${y}: the button covers ${Math.round(over)} px of the first row`);
        if (at.tall !== start.tall)
            wrong.push(`${y}: the page got ${at.tall - start.tall} px taller`);
        const room = at.bar - at.go.height;
        if (at.first.bottom < room - 1 && at.last.bottom > 0 && at.go.bottom > at.bar + 1)
            wrong.push(`${y}: the first row is read and the button is out of view`);
    }
    return wrong;
}

/** Sunday afternoon with nothing to do: some starters done, some playing, some to come, and
 * the chance up since the first look. */
function gameDay(odds) {
    const best = lineupAdvice().best.map((seat, i) => ({
        ...seat,
        player: {
            ...(seat.player ?? { playerId: "D", name: "Denver Broncos", team: "DEN" }),
            projected: 9,
            low: i < 3 ? 12 : 3,
            high: i < 3 ? 12 : 20,
            kickoff: new Date().toISOString(),
            ...(i < 5 && { scored: i < 3 ? 12 : 4, locked: true }),
        },
    }));
    const still = { holes: [], changes: [], autoSubs: [], oddsIfTheyFix: null, oddsBest: odds };
    const live = { ...lineupAdvice(true).live, left: 6, opponentLeft: 7 };
    return { ...lineupAdvice(), ...still, best, live, oddsSet: odds };
}

/** On a quiet game day the starters' points and the moved chance show, clear of the link. */
async function quiet(settings) {
    const page = await browser.newPage({ ...settings, serviceWorkers: "block" });
    page.setDefaultTimeout(WAIT);
    let odds = 0.58;
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        const nothing = { moves: [], streams: [], irReturns: [], alerts: [], lockHold: "" };
        if (path.endsWith("/followed")) return route.fulfill({ json: followedPlayers() });
        const answer = path.endsWith("/lineup")
            ? gameDay(odds)
            : path.endsWith("/waivers")
              ? { ...waiverAdvice(), ...nothing }
              : null;
        return route.fulfill({
            status: answer === null ? 503 : 200,
            contentType: "application/json",
            body: JSON.stringify(answer ?? { detail: "Not found" }),
        });
    });
    await remember(page);
    await page.goto(`${base}/league/`);
    await page.locator(".otl-face-pts").first().waitFor();
    odds = 0.8;
    await page.reload();
    await page.locator(".otl-moved").waitFor();
    await page.getByText("Nothing to do right now.").waitFor();
    const found = await page.evaluate(() => {
        const box = (at) => document.querySelector(at).getBoundingClientRect();
        const [moved, both] = [box(".otl-moved"), box(".otl-seeboth")];
        return {
            clear: moved.right <= both.left + 1 || moved.bottom <= both.top + 6,
            // Named rows where the page has two columns (#2952), faces on a phone.
            faces: document.querySelectorAll(".otl-face-score, .otl-named li .otl-face-pts").length,
            wide: document.documentElement.scrollWidth - globalThis.innerWidth,
        };
    });
    const { width } = settings.viewport;
    check(
        found.clear && found.faces === 9 && found.wide <= 0,
        `a quiet game day at ${width} px: nine starters with points, and the moved chance is clear of the link ${JSON.stringify(found)}`,
    );
    await page.close();
}

/** A consolation game under way with the chance down since the morning (#1607): the card is at
 * its tallest for a week with one opponent, and the first job must still be readable when the
 * page opens. The move, the count of players left and "See both lineups" keep off each other. */
async function consolation(settings) {
    const page = await browser.newPage({ ...settings, serviceWorkers: "block" });
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/followed")) return route.fulfill({ json: followedPlayers() });
        const answer = path.endsWith("/lineup")
            ? consolationLineup(0.16)
            : path.endsWith("/waivers")
              ? { ...waiverAdvice(), irReturns: [] }
              : null;
        return route.fulfill({
            status: answer === null ? 503 : 200,
            contentType: "application/json",
            body: JSON.stringify(answer ?? { detail: "Not found" }),
        });
    });
    await remember(page);
    await sawThisMorning(page, "900000000000000001", 0.28);
    await page.goto(`${base}/league/`);
    await page.locator(".otl-moved").waitFor();
    // The pickups are the only jobs, so they come without a heading of their own.
    await page.locator(".otl-go").waitFor();
    await page.waitForLoadState("networkidle");
    await settle(page);
    const { words, bar, go } = await places(page);
    const card = await page.evaluate(() => {
        const box = (at) => document.querySelector(`.otl-match ${at}`).getBoundingClientRect();
        // The words of the line, not its box: the line keeps room at its right for the link.
        const words = document.createRange();
        words.selectNodeContents(document.querySelector(".otl-match .otl-left"));
        const [moved, both, left] = [
            box(".otl-moved"),
            box(".otl-seeboth"),
            words.getBoundingClientRect(),
        ];
        const apart = (a, b) =>
            a.right <= b.left ||
            b.right <= a.left ||
            a.bottom <= b.top + 6 ||
            b.bottom <= a.top + 6;
        return {
            head: document.querySelector(".otl-match-head").textContent,
            moved: document.querySelector(".otl-match .otl-moved").textContent,
            clear: apart(moved, both) && apart(left, both) && apart(moved, left),
            inside: moved.left >= box(".otl-odds-line").left - 1,
            wide: document.documentElement.scrollWidth - globalThis.innerWidth,
        };
    });
    const { width } = settings.viewport;
    check(
        card.head.includes("Consolation game") &&
            !card.head.includes("title run") &&
            card.moved === "down from 28% at 11:20 AM",
        `a consolation week at ${width} px: the heading names the game in two words and the move is said ("${card.head}", "${card.moved}")`,
    );
    check(
        card.clear && card.inside && card.wide <= 0,
        `a consolation week at ${width} px: the move, the players left and "See both lineups" keep off each other ${JSON.stringify(card)}`,
    );
    if (settings === PHONE) {
        const hidden = words.filter(
            (w) => w.bottom > bar || (w.bottom > go.top && w.top < go.bottom),
        );
        check(
            words.length === 2 && hidden.length === 0,
            `a consolation week with a moved chance: the first job's name and points show at once (${words.map((w) => w.text).join(", ")}) ${JSON.stringify(hidden)}`,
        );
    }
    await page.close();
}

/** With no move to make on Waivers the free players are on the first screen: the first one's
 * row starts at or above 420 px of a 390 x 844 phone, stays slim, and nothing moves under it
 * (#1961). */
async function nothingToClaim() {
    const settings = { ...PHONE, viewport: { width: 390, height: 844 } };
    const page = await browser.newPage({ ...settings, serviceWorkers: "block" });
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        const nothing = { moves: [], streams: [], irReturns: [], alerts: [], lockHold: "" };
        const answer = path.endsWith("/waivers")
            ? { ...waiverAdvice(), ...nothing, projectionsAt: new Date().toISOString() }
            : path.endsWith("/free")
              ? freePlayers(new URL(route.request().url()).searchParams.get("position"))
              : path.endsWith("/followed")
                ? followedPlayers()
                : null;
        return route.fulfill({
            status: answer === null ? 503 : 200,
            contentType: "application/json",
            body: JSON.stringify(answer ?? { detail: "Not found" }),
        });
    });
    await remember(page);
    await page.goto(`${base}/league/`);
    await page
        .getByRole("group", { name: "Section" })
        .getByRole("button", { name: "Waivers", exact: true })
        .click();
    await page.locator(".otl-slim").first().waitFor();
    await page.waitForLoadState("networkidle");
    await settle(page);
    const found = await page.evaluate(() => {
        const followed = document.querySelector('[aria-labelledby="otl-followed-title"]');
        const rows = [...document.querySelectorAll(".otl-slim")].filter(
            (row) => !followed?.contains(row),
        );
        // A followed player who is free says it beside his team, so his row is as slim.
        const free = [...(followed?.querySelectorAll(".otl-slim") ?? [])].find((row) =>
            row.textContent.includes("Free now"),
        );
        return {
            followedFree: free?.getBoundingClientRect().height ?? 0,
            top: rows[0].getBoundingClientRect().top,
            // Rows whose name takes one line: a longer name takes two rather than being cut.
            tallest: Math.max(
                ...rows
                    .filter(
                        (row) =>
                            row.querySelector(".otl-job-title").getBoundingClientRect().height < 30,
                    )
                    .map((row) => row.getBoundingClientRect().height),
            ),
            tall: document.documentElement.scrollHeight,
            y: globalThis.scrollY,
        };
    });
    check(
        found.top + found.y <= 420,
        `with no move on Waivers the first free player starts on the first screen (${Math.round(found.top)} px)`,
    );
    check(
        // Three lines, a tag on the second, and the row's space over and under them.
        found.tallest <= 78,
        `a free player's closed row is slim (${Math.round(found.tallest)} px)`,
    );
    check(
        found.followedFree > 0 && found.followedFree <= 72,
        `a followed free player's row is slim (${Math.round(found.followedFree)} px)`,
    );
    await page.evaluate(() => globalThis.scrollTo(0, 400));
    await settle(page);
    const later = await page.evaluate(() => document.documentElement.scrollHeight);
    check(later === found.tall, `Waivers keeps its height (${found.tall} then ${later})`);
    await bigNumbersFall(page);
    await page.close();
}

/** Under every position and both orders each list goes by the big number on its rows (#3095),
 * and nothing is cut on the narrowest phone. */
async function bigNumbersFall(page) {
    const card = page.locator(".otl-free:has(.otl-free-tabs)");
    const tabs = await card
        .getByRole("group", { name: "Position" })
        .getByRole("button")
        .allTextContents();
    check(tabs.length > 3, `the free players have their positions (${tabs.join(", ")})`);
    for (const width of [390, 320]) {
        await page.setViewportSize({ width, height: 844 });
        for (const order of ["This week", "Next 3 weeks"])
            for (const tab of tabs) {
                await card.getByRole("button", { name: order, exact: true }).click();
                await card.getByRole("button", { name: tab, exact: true }).first().click();
                await page.waitForLoadState("networkidle");
                await settle(page);
                const { lists, over } = await card.evaluate((free) => {
                    const groups = [...free.querySelectorAll(".otl-free-group")];
                    return {
                        lists: (groups.length > 0 ? groups : [free]).map((list) =>
                            [
                                ...list.querySelectorAll(
                                    ".otl-slim:not([data-gone]) .otl-slim-pts",
                                ),
                            ].map((points) => Number(points.textContent)),
                        ),
                        over: [...free.querySelectorAll(".otl-slim *, .otl-free-order *")].filter(
                            (part) =>
                                !part.closest(".otl-owned, .ot-sr") &&
                                part.getBoundingClientRect().right >
                                    free.getBoundingClientRect().right,
                        ).length,
                    };
                });
                check(
                    lists.flat().length > 0 &&
                        lists.every((list) => list.every((n, i) => i === 0 || n <= list[i - 1])),
                    `${tab}, ${order}: the big numbers fall (${JSON.stringify(lists)})`,
                );
                check(over === 0, `${tab}, ${order}: nothing runs out of the card at ${width} px`);
            }
    }
}

try {
    await nothingToClaim();
    await Promise.all([PHONE, TINY, { viewport: { width: 1366, height: 768 } }].map(quiet));
    await Promise.all([PHONE, TINY].map(consolation));
    for (const live of [false, true]) {
        const when = live ? "during games" : "before kickoff";
        for (const tab of ["This week", "Lineup", "Waivers"]) {
            const page = await open(PHONE, live, tab);
            if (tab === "This week") {
                const { words, bar, go } = await places(page);
                const hidden = words.filter(
                    (w) => w.bottom > bar || (w.bottom > go.top && w.top < go.bottom),
                );
                check(
                    words.length === 2 && hidden.length === 0,
                    `${when}, the first job's name and points show at once (${words.map((w) => w.text).join(", ")}) ${JSON.stringify(hidden)}`,
                );
            }
            const wrong = await readDown(page);
            check(
                wrong.length === 0,
                `${tab}, ${when}: the button waits for the first row, then stays ${wrong.join("; ")}`,
            );
            await page.close();
        }
    }
    const page = await open(TINY, false, "This week");
    await page.evaluate(() => (document.documentElement.style.fontSize = "32px"));
    await page.reload();
    await page.evaluate(() => (document.documentElement.style.fontSize = "32px"));
    await page.locator(".otl-group", { hasText: "Pickups" }).waitFor();
    await page.evaluate(() => globalThis.scrollTo(0, 1200));
    await settle(page);
    const large = await places(page);
    check(
        !large.sticks || large.go.height <= 568 / 4,
        `in twice the text on a 320 px phone the button takes a quarter of the screen at most (${Math.round(large.go.height)} px, ${large.sticks ? "in view" : "in its place"})`,
    );
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
