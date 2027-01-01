// How much small print stands between a manager and what to do, on the three League tabs
// at 390 px (issue #1301): the words of the visible notes outside closed folds stay under
// a limit, no note is amber, and each tab has exactly one "About these numbers" fold.
//
//   npm run build:dashboard && node tests/e2e/small-print.e2e.mjs
//
// Nothing reaches the internet: the build is served from 127.0.0.1 and every API call and
// photo is answered here. Every wait has a limit, and the run is stopped after two minutes.
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";
import { SILHOUETTE } from "./trades-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const LEAGUE = "1180208371531350016";
const LIMITS = [
    ["This week", 30],
    ["Lineup", 40],
    ["Waivers", 60],
];
const NOTES = ".otl-note, .otl-window, .otl-age, .otl-sure, .otl-job-by, .otl-ir";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

async function answer(page) {
    await page.route(/sleepercdn\.com|espncdn\.com/, (route) =>
        route.fulfill({ status: 200, contentType: "image/svg+xml", body: SILHOUETTE }),
    );
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.startsWith("/api/v1/sleeper/users/"))
            return json(route, [
                { leagueId: LEAGUE, name: "Office League", teams: 12, guillotine: false },
            ]);
        if (path.endsWith("/lineup")) return json(route, lineupAdvice());
        if (path.includes("/sleeper/leagues/")) return json(route, waiverAdvice());
        // As the server says it. A 404 put "Couldn't check your alerts." on Lineup or not,
        // by how fast it came, so the count of its words changed from run to run.
        if (path === "/api/v1/alerts") return json(route, { available: false });
        return json(route, { detail: "Not in this test." }, 503);
    });
}

/** The notes on screen: their words, any amber one, and the folds on the tab. */
function smallPrint(page) {
    return page.evaluate((selector) => {
        const amber = document.createElement("i");
        amber.style.color = "var(--ot-accent-text)";
        document.body.append(amber);
        const amberColor = globalThis.getComputedStyle(amber).color;
        amber.remove();
        const shown = [...document.querySelectorAll(selector)].filter(
            (el) => el.checkVisibility() && el.closest("details:not([open])") === null,
        );
        const words = (el) => el.innerText.split(/\s+/).filter((word) => word !== "").length;
        const longTags = [...document.querySelectorAll(".otl-job-tags .otl-tag")]
            .map((el) => (el.querySelector("[aria-hidden]") ?? el).innerText)
            .filter((text) => words({ innerText: text }) > 4);
        return {
            said: shown.map((el) => el.innerText),
            longTags,
            words: shown.reduce((sum, el) => sum + words(el), 0),
            amber: shown.filter((el) => globalThis.getComputedStyle(el).color === amberColor)
                .length,
            folds: [...document.querySelectorAll(".ots-about:not(.otl-compare-fold)")].filter(
                (el) => el.checkVisibility(),
            ).length,
        };
    }, NOTES);
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const page = await browser.newPage(PHONE);
        page.setDefaultTimeout(WAIT);
        await answer(page);
        // The fixtures' own afternoon, so nothing has grown old since they were written.
        await page.clock.setFixedTime(new Date("2026-12-15T17:00:00Z"));
        await page.goto(`http://127.0.0.1:${server.address().port}/league/`);
        await page.evaluate((league) => {
            const store = globalThis.localStorage;
            store.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            store.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: league, username: "someone" }),
            );
        }, LEAGUE);
        await page.reload();
        for (const [tab, limit] of LIMITS) {
            await page.getByRole("button", { name: tab, exact: true }).first().click();
            // The tab answers the tap before its page is drawn: not the last tab's fold.
            await page.locator("h1").filter({ hasText: tab }).waitFor();
            await page.locator(".ots-about").first().waitFor();
            // Count the page as it stays, not while it still looks for a pickup or the alerts.
            await page.waitForLoadState("networkidle");
            await page.getByText("Looking on waivers").waitFor({ state: "hidden" });
            const found = await smallPrint(page);
            check(
                found.longTags.length === 0,
                `${tab}: tags are short ${found.longTags.join("; ")}`,
            );
            if (process.env.OTC_SAID) console.log(found.said);
            check(found.words <= limit, `${tab}: ${found.words} words of notes, at most ${limit}`);
            check(found.amber === 0, `${tab}: no amber note (${found.amber})`);
            check(found.folds === 1, `${tab}: one fold of explanations (${found.folds})`);
        }
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
}

await main();
