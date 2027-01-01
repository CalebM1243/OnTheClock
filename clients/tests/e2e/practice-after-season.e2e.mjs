// The Draft page's way to a practice draft once a league's season is over (issue #1494), in
// Chromium on a phone: on 14 January and on 1 July, someone whose league has finished gets
// from Draft to Practice in one tap, opened on that league's settings; while the season is on
// the row is not there; and the row is a 44 px target that doesn't push the page sideways.
//
//   npm run build:dashboard && node tests/e2e/practice-after-season.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, SMALL_PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const ID = "1190000000000000101";
const GOOGLE = { google: true, signedIn: true, email: "casey@example.com" };
const KEPT = {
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
        slot: 3,
    }),
    "ontheclock.ready.v1": JSON.stringify({
        facts: {
            [`sleeper:${ID}`]: { dateMs: null, readAt: Date.UTC(2027, 7, 14), drafted: true },
        },
    }),
};
const SCENES = [
    { name: "14 January, season over", now: "2028-01-14T15:00:00Z", status: "complete", row: true },
    { name: "1 July, season over", now: "2028-07-01T15:00:00Z", status: "complete", row: true },
    {
        name: "21 September, season on",
        now: "2027-09-21T15:00:00Z",
        status: "in_season",
        row: false,
    },
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

async function open(browser, base, scene, device) {
    const context = await browser.newContext({
        ...device,
        timezoneId: "America/Chicago",
        locale: "en-US",
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.clock.setFixedTime(new Date(scene.now));
    await page.route("**/auth/me", (route) => route.fulfill({ json: GOOGLE }));
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        if (url.includes("/users/"))
            return route.fulfill({
                json: [
                    {
                        leagueId: ID,
                        name: "Sunday Crew",
                        status: scene.status,
                        draftId: "777",
                        draftStart: null,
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
                    status: scene.status,
                    draftId: "777",
                    name: "Sunday Crew",
                    draftSlot: null,
                    draftStart: null,
                    draftStatus: "complete",
                    hasPlayers: true,
                },
            });
        if (url.includes("draft-reading")) return route.fulfill({ json: {} });
        // Not 404: a page takes that to mean the league is gone.
        return route.fulfill({ status: 503, json: {} });
    });
    await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
    await page.addInitScript((kept) => {
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
    }, KEPT);
    await page.goto(`${base}/`, { waitUntil: "load" });
    await page.locator(".otd-lobby .otd-done").waitFor();
    await page.locator(".otd-privacy").waitFor();
    return { context, page };
}

const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const scene of SCENES) {
        const { context, page } = await open(browser, base, scene, PHONE);
        const row = page.getByRole("link", { name: "Practice a draft", exact: true });
        if (!scene.row) {
            await page.getByRole("link", { name: "See your week" }).waitFor();
            check((await row.count()) === 0, `${scene.name}: no practice row`);
            await context.close();
            continue;
        }
        await page.getByRole("link", { name: "See the season recap" }).waitFor();
        await row.waitFor();
        const box = await row.boundingBox();
        check(box !== null && box.height >= 44, `${scene.name}: the row is 44 px tall or more`);
        check(
            box !== null && box.y + box.height <= PHONE.viewport.height,
            `${scene.name}: the row is on the first screen of a phone`,
        );
        await row.click();
        await page.waitForURL((url) => url.pathname === "/app/practice/");
        const at = new URL(page.url());
        check(at.searchParams.get("league") === ID, `${scene.name}: Practice opens on the league`);
        check(!page.url().includes("777"), `${scene.name}: the old draft is not what opens`);
        await page.getByRole("heading", { level: 1 }).first().waitFor();
        await context.close();
    }
    // The narrowest phone: three rows and nothing off the side.
    const { context, page } = await open(browser, base, SCENES[0], SMALL_PHONE);
    await page.getByRole("link", { name: "Practice a draft", exact: true }).waitFor();
    const wide = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    check(wide <= 0, "at the narrowest phone nothing runs off the side");
    await context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
