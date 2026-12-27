// The hand-off to Sleeper (#2003), on a 390 x 844 phone: "Set it on Sleeper" lists the two
// swaps with one button to the league, and coming back reads again and ticks them off, one
// at a time, until it says "All set" (within 15 seconds, with no tap). axe finds nothing in
// the sheet, and what it says is in a status line.
//
//   npm run build:dashboard && node tests/e2e/hand-off.e2e.mjs
//
// Made-up league and players; nothing reaches the internet. OTC_SHOTS=<folder> keeps pictures.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS;
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const LEAGUE = "900000000000000001";
const kickoff = new Date(Date.now() + 3 * 3600_000).toISOString();
const player = (name, position, projected) => ({
    playerId: name,
    name,
    position,
    team: "KC",
    injury: null,
    projected,
    counted: null,
    low: 3,
    high: 20,
    kickoff,
});
const [qb, rb1, rb2, wr1, wr2, te] = [
    player("Sam Archer", "QB", 18),
    player("Theo Banks", "RB", 7),
    player("Luis Cole", "RB", 11),
    player("Dre Dunn", "WR", 13),
    player("Max Ellis", "WR", 6),
    player("Owen Frost", "TE", 8),
];
const rbNew = player("Kai Grant", "RB", 14);
const wrNew = player("Noa Hale", "WR", 12);
const swap = (start, sit) => ({ start, sit, pointsChange: 6, oddsChange: 0.04, moves: [] });
const seats = (...players) =>
    ["QB", "RB", "RB", "WR", "WR", "TE"].map((slot, i) => ({ slot, player: players[i] }));

/** The made-up lineup after none, one or both swaps. */
function lineup(made) {
    const set = [qb, made > 0 ? rbNew : rb1, rb2, wr1, made > 1 ? wrNew : wr2, te];
    const changes = [swap(rbNew, rb1), swap(wrNew, wr2)].slice(made);
    return {
        week: 16,
        team: "Maple Street Mules",
        opponent: "Harbor Herons",
        noOdds: null,
        notes: [],
        startersKnown: true,
        fine: changes.length === 0,
        oddsSet: 0.41 + made * 0.07,
        oddsBest: 0.55,
        oddsIfTheyFix: null,
        pointsSet: 98,
        pointsBest: 111,
        weeklySource: "sleeper",
        opponentPoints: 104,
        holes: [],
        changes,
        upside: null,
        closeCalls: [],
        best: seats(qb, rbNew, rb2, wr1, wrNew, te),
        ...(changes.length > 0 && { setSeats: seats(...set) }),
        projectionsAt: new Date().toISOString(),
    };
}

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);
const axe = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

async function run(colorScheme) {
    const page = await browser.newPage({
        ...PHONE,
        colorScheme,
        deviceScaleFactor: 2,
        serviceWorkers: "block",
        reducedMotion: "reduce",
    });
    page.setDefaultTimeout(WAIT);
    let made = 0;
    const reads = [];
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const url = new URL(route.request().url());
        const found = url.pathname.endsWith("/lineup");
        if (found) reads.push(url.searchParams.get("refresh"));
        return route.fulfill({
            status: found ? 200 : 503,
            contentType: "application/json",
            body: JSON.stringify(found ? lineup(made) : { detail: "Not found" }),
        });
    });
    await page.addInitScript((leagueId) => {
        const keep = (key, value) => globalThis.localStorage.setItem(key, JSON.stringify(value));
        keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
        keep("ontheclock.league.v1", { leagueId, username: "someone" });
    }, LEAGUE);
    await page.goto(`${base}/league/#lineup`);
    const shot = async (name) => {
        if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}-${colorScheme}.png`) });
    };
    const set = page.getByRole("button", { name: "Set it on Sleeper" });
    await set.waitFor();
    await shot("1-lineup");
    await set.click();
    const sheet = page.locator("dialog.otl-hand[open]");
    await sheet.waitFor();
    await shot("2-moves");
    const link = sheet.getByRole("link", { name: "Open Sleeper" });
    check(
        (await link.getAttribute("href")) === `https://sleeper.com/leagues/${LEAGUE}/team` &&
            (await link.getAttribute("target")) === "_blank",
        `${colorScheme}: one button opens the league in a new tab, with nothing but its id`,
    );

    /** The page is hidden or shown, as when the person goes to Sleeper and comes back. */
    const see = (state) =>
        page.evaluate((next) => {
            Object.defineProperty(document, "visibilityState", {
                configurable: true,
                get: () => next,
            });
            document.dispatchEvent(new Event("visibilitychange"));
        }, state);
    const said = (words) => sheet.getByRole("status").filter({ hasText: words }).waitFor();

    await see("hidden");
    made = 1;
    await see("visible");
    await said("1 left: Tap WR, choose Noa Hale.");
    await shot("3-one-left");
    await see("hidden");
    await see("visible");
    const back = Date.now();
    await page.waitForTimeout(1000);
    made = 2; // Sleeper is a moment late to say so
    await said("All set. Your lineup matches the advice.");
    check(
        Date.now() - back < 15_000,
        `${colorScheme}: "All set" is there within 15 seconds (${Date.now() - back} ms)`,
    );
    await shot("4-all-set");
    check(
        reads.filter((refresh) => refresh === "true").length >= 2 && reads[0] === null,
        `${colorScheme}: the reads on coming back are fresh ones (${reads.join(" ")})`,
    );
    await page.addScriptTag({ content: axe });
    const found = await page.evaluate(async () => {
        const { violations } = await globalThis.axe.run(document.querySelector("dialog.otl-hand"));
        return violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`);
    });
    check(found.length === 0, `${colorScheme}: axe finds nothing in the sheet ${found.join("; ")}`);
    const wide = await page.evaluate(
        () => document.documentElement.scrollWidth - globalThis.innerWidth,
    );
    check(wide <= 0, `${colorScheme}: nothing is wider than the phone`);
    await sheet.getByRole("button", { name: "Close" }).click();
    await sheet.waitFor({ state: "detached" });
    check(
        (await page.getByRole("button", { name: "Set it on Sleeper" }).count()) === 0,
        `${colorScheme}: with both made, the page offers no more moves`,
    );
    await page.close();
}

try {
    await run("dark");
    await run("light");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
