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
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";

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
            faces: document.querySelectorAll(".otl-face-score").length,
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

try {
    await Promise.all([PHONE, TINY, { viewport: { width: 1366, height: 768 } }].map(quiet));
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
