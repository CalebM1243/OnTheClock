// "Practice in this league" for an ESPN league (#996), in a real Chromium against a
// stand-in server: from the League page's card to a started practice draft in that league,
// and a league the server hasn't kept is said so instead of replaced.
//
//   npm run build:dashboard && node tests/e2e/practice-espn-link.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the run stops after a minute.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, check, serve } from "./audit.mjs";
import { practicePlayers, practiceState } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000);

// What the practice page lists (its own shape), and what the League page reads.
const LEAGUES = [
    { leagueId: "11", name: "Work", season: 2027, teams: 10, draftType: "snake", yourTeam: "A" },
    { leagueId: "22", name: "Family", season: 2027, teams: 12, draftType: "snake", yourTeam: "B" },
];
const keptLeague = (leagueId) => ({
    leagueId,
    name: `League ${leagueId}`,
    season: 2027,
    readAt: "2027-08-11T12:00:00Z",
    teams: 12,
    slots: {},
    guillotine: false,
    seasonOver: false,
    drafted: false,
});

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** The League page's card, then the practice page, with a stand-in server that starts the
 * draft it is asked for (12 teams, the person's spot 4). */
async function open(browser, base, { chosen, kept }) {
    // A small phone: Start must be on the first screen the card opens.
    const page = await browser.newPage({ viewport: { width: 390, height: 664 } });
    page.setDefaultTimeout(WAIT);
    const posts = [];
    // The real server serves the build under /app/; the stand-in serves it at the root.
    await page.route("**/app/**", (route) => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith("/api/")) return route.fallback();
        return route.continue({
            url: `${url.origin}${url.pathname.replace(/^\/app/, "")}${url.search}`,
        });
    });
    await page.route("**/api/v1/**", async (route) => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        if (path.endsWith("/espn/leagues")) return json(route, kept);
        if (path.endsWith("/practice/espn-leagues")) return json(route, LEAGUES);
        if (path.endsWith("/players") && path.includes("/practice/"))
            return json(route, practicePlayers());
        if (path.includes("/practice")) {
            if (request.method() === "POST") posts.push(JSON.parse(request.postData() ?? "{}"));
            return json(route, practiceState(), request.method() === "POST" ? 201 : 200);
        }
        return json(route, { detail: "Not in this test." }, 404);
    });
    await page.goto(`${base}/league/`);
    await page.evaluate((id) => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        store.setItem("ontheclock.league.platform.v1", "espn");
        store.setItem("ontheclock.league.espn.v1", id);
    }, chosen);
    await page.reload();
    return { page, posts };
}

async function main() {
    const executablePath = process.env.OTC_CHROMIUM;
    if (executablePath && !existsSync(executablePath)) throw new Error("OTC_CHROMIUM is not there");
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        // From the card of an undrafted ESPN league: two presses to a started draft.
        const card = await open(browser, base, {
            chosen: "22",
            kept: [keptLeague("11"), keptLeague("22")],
        });
        await card.page.getByRole("button", { name: "Your draft", exact: true }).click();
        await card.page.getByRole("link", { name: "Practice in this league" }).click();
        await card.page.getByRole("heading", { name: "Family" }).waitFor();
        const start = card.page.getByRole("button", { name: "Start the practice draft" });
        await start.and(card.page.locator(":enabled")).waitFor();
        // Before any scroll: the whole button is in the window, and nothing lies over it.
        const inSight = await start.evaluate((button) => {
            const box = button.getBoundingClientRect();
            const at = (y) => document.elementFromPoint(box.x + box.width / 2, y);
            return (
                globalThis.scrollY === 0 &&
                [box.top + 2, box.bottom - 2].every((y) => at(y) === button)
            );
        });
        check(inSight, "Start is on the first screen of a phone");
        await start.click();
        await card.page.getByText("You're on the clock.").waitFor();
        check(card.posts[0]?.espnLeague === "22", "the draft starts in the card's league");
        check(
            (await card.page.getByText("Latest picks").count()) > 0 &&
                card.page.url().includes("espn=22"),
            "the board shows the started 12-team draft",
        );
        await card.page.close();

        // A league the server hasn't kept: said so, the box shows its first line.
        const missing = await open(browser, base, { chosen: "22", kept: [keptLeague("22")] });
        await missing.page.goto(`${base}/app/practice/?espn=99`);
        await missing.page.getByText(/Open this league on ESPN on your computer once/).waitFor();
        await missing.page.getByRole("button", { name: "Start the practice draft" }).click();
        await missing.page.waitForTimeout(300);
        check(missing.posts.length === 0, "an unkept league starts nothing in another one");
        await missing.page.close();
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error.message);
        process.exit(1);
    });
