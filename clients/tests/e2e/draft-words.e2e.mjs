// The Draft page's line under the title for a league that drafts by auction (issue #1631), in
// Chromium at 320, 390 and 1366 px: the auction line takes exactly the room of the usual one,
// so the card under it stands where the page's first paint drew it, and the app itself never
// draws the usual line on the way to it.
//
//   npm run build:dashboard && node tests/e2e/draft-words.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const ID = "1190000000000000101";
const DRAFT = Date.UTC(2027, 7, 29, 0, 0);
const AUCTION = "Follow an auction from this device: what to bid, and when to let go.";
const USUAL = "Follow a draft from this device: who to take, and who will still be there.";
const kept = (auction) => ({
    "ontheclock.front.signedin.v1": "1",
    "ontheclock.league.v1": JSON.stringify({
        leagueId: ID,
        username: "casey",
        name: "Sunday Crew",
    }),
    "ontheclock.setup.v1": JSON.stringify({
        source: { kind: "sleeper", id: ID },
        platform: "sleeper",
        teams: 12,
        scoring: "ppr",
        scoringChecked: true,
        settingsRead: true,
        formatRead: true,
        slot: 0,
        auction,
        budget: 200,
    }),
    "ontheclock.ready.v1": JSON.stringify({
        facts: {
            [`sleeper:${ID}`]: { dateMs: DRAFT, readAt: Date.UTC(2027, 7, 14), drafted: false },
        },
    }),
});

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** Opens the page and says where its lead card stands, and every line that was seen under the
 * title from the first paint on. */
async function measure(browser, base, auction, width) {
    const context = await browser.newContext({
        viewport: { width, height: 844 },
        timezoneId: "America/Chicago",
        locale: "en-US",
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.clock.setFixedTime(new Date("2027-08-14T15:00:00Z"));
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: true, email: "casey@example.com" } }),
    );
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        if (url.includes("/users/"))
            return route.fulfill({
                json: [
                    {
                        leagueId: ID,
                        name: "Sunday Crew",
                        status: "pre_draft",
                        draftId: "777",
                        draftStart: DRAFT,
                        teams: 12,
                        season: "2027",
                        formatName: "PPR",
                        guillotine: false,
                        lastSeason: false,
                        previousLeagueId: null,
                    },
                ],
            });
        if (url.includes(`/sleeper/leagues/${ID}`))
            return route.fulfill({
                json: {
                    status: "pre_draft",
                    draftId: "777",
                    name: "Sunday Crew",
                    draftSlot: null,
                    draftStart: DRAFT,
                    draftStatus: "pre_draft",
                    hasPlayers: false,
                },
            });
        if (url.includes("draft-reading")) return route.fulfill({ json: {} });
        return route.fulfill({ status: 503, json: {} });
    });
    await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
    await page.addInitScript((saved) => {
        for (const [key, value] of Object.entries(saved))
            globalThis.localStorage.setItem(key, value);
        // Every line the app itself draws under the title (the page's first paint, drawn at
        // build time, can't know the league and is replaced in one step).
        globalThis.seenLines = [];
        const note = () => {
            const line = document.querySelector("form.otd-setup > p:first-of-type")?.textContent;
            if (line && !globalThis.seenLines.includes(line)) globalThis.seenLines.push(line);
        };
        new globalThis.MutationObserver(note).observe(document, { childList: true, subtree: true });
    }, kept(auction));
    await page.goto(`${base}/`, { waitUntil: "load" });
    await page.locator(".otd-lobby .otd-lead").waitFor();
    await page.locator(".otd-privacy").waitFor();
    const found = await page.evaluate(() => {
        const line = document.querySelector("form.otd-setup > p:first-of-type");
        return {
            lines: globalThis.seenLines,
            height: line.getBoundingClientRect().height,
            card: document.querySelector(".otd-lobby .otd-lead").getBoundingClientRect().top,
            wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        };
    });
    await context.close();
    return found;
}

const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const width of [320, 390, 1366]) {
        const usual = await measure(browser, base, false, width);
        const auction = await measure(browser, base, true, width);
        const what = `${width} px`;
        check(
            auction.lines.length === 1 && auction.lines[0] === AUCTION,
            `${what}: the app only ever draws the auction line for an auction league (${JSON.stringify(auction.lines)})`,
        );
        check(
            usual.lines.length === 1 && usual.lines[0] === USUAL,
            `${what}: the app draws the usual line for a snake league (${JSON.stringify(usual.lines)})`,
        );
        check(
            Math.abs(auction.height - usual.height) < 1 && Math.abs(auction.card - usual.card) < 1,
            `${what}: the card stands where it does for a snake league (${auction.card} against ${usual.card})`,
        );
        check(auction.wide <= 0, `${what}: nothing runs off the side`);
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
