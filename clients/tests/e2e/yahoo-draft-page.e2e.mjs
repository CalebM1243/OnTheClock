// The Draft page for a chosen Yahoo league before its draft (issue #1507), in a real
// browser on two phones and a laptop, dark and light: the league's card counts down, says
// that Yahoo drafts can't be followed live yet, offers practice and credits Yahoo, with one
// read of the league. And with a Sleeper league chosen, or none, nothing is asked about
// Yahoo: Yahoo leagues are behind a switch on the server, and off for nearly everyone.
//
//   npm run build:dashboard && node tests/e2e/yahoo-draft-page.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here. Made-up league.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const LAPTOP = { viewport: { width: 1366, height: 768 } };
const ID = "461000006288";
const NAME = "Made Up League";
const NOW = Date.UTC(2027, 7, 14, 15, 0);
const DRAFT = Date.UTC(2027, 7, 29, 0, 0);
const CANT = "We can't follow Yahoo drafts live yet.";
const CREDIT = "Fantasy data provided by Yahoo Fantasy";

const setup = {
    teamName: null,
    leagueName: NAME,
    status: "pre_draft",
    unread: [],
    scoringNotRead: 0,
    league: {
        teams: 12,
        lineup: "1qb",
        scoring: "half",
        bench: 6,
        flex: 1,
        tePremium: 0,
        kicker: true,
        slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
        passTd: 4,
        defenders: 0,
        draftType: "snake",
        reversalRound: 0,
        formatName: "",
        slot: 3,
        budget: 200,
        maxKeepers: null,
        draftDate: DRAFT,
        drafted: false,
        scoringLeftOut: [],
        catchPoints: null,
        leagueTeams: null,
        leagueBudget: null,
    },
};

const YAHOO = {
    "ontheclock.front.signedin.v1": "1",
    "ontheclock.league.platform.v1": "yahoo",
    "ontheclock.league.yahoo.v1": JSON.stringify({ leagueId: ID, name: NAME }),
};
const SLEEPER = {
    "ontheclock.front.signedin.v1": "1",
    "ontheclock.league.platform.v1": "sleeper",
    "ontheclock.league.v1": JSON.stringify({
        leagueId: "1190000000000000101",
        username: "casey",
        name: "Sunday Crew",
    }),
};
const NOBODY = { "ontheclock.front.signedin.v1": "1" };

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** A page that keeps `saved`, with every request answered here; `asked` gets each address
 * under /yahoo/. */
async function open(browser, base, device, colorScheme, saved, asked) {
    const context = await browser.newContext({
        ...device,
        colorScheme,
        timezoneId: "America/Chicago",
        locale: "en-US",
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.clock.setFixedTime(new Date(NOW));
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: true, email: "casey@example.com" } }),
    );
    await page.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        if (pathname.includes("/yahoo/")) asked.push(pathname);
        if (pathname.endsWith(`/yahoo/leagues/${ID}/setup`)) return route.fulfill({ json: setup });
        if (pathname.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        if (pathname.includes("/users/")) return route.fulfill({ json: [] });
        if (pathname.includes("draft-reading")) return route.fulfill({ json: {} });
        return route.fulfill({ status: 503, json: {} });
    });
    await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
    await page.addInitScript((keys) => {
        for (const [key, value] of Object.entries(keys))
            globalThis.localStorage.setItem(key, value);
    }, saved);
    await page.goto(`${base}/`, { waitUntil: "load" });
    return { context, page };
}

const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const colorScheme of ["dark", "light"])
        for (const [name, device] of [
            ["390 px", PHONE],
            ["360 px", SMALL_PHONE],
            ["1366 px", LAPTOP],
        ]) {
            const asked = [];
            const what = `a Yahoo league, ${name}, ${colorScheme}`;
            const { context, page } = await open(browser, base, device, colorScheme, YAHOO, asked);
            await page.getByRole("heading", { name: NAME }).waitFor();
            await page.getByText(CANT).waitFor();
            check((await page.getByRole("timer").count()) === 1, `${what}: counts down`);
            check(
                (await page.getByText("You pick 3rd of 12").count()) === 1,
                `${what}: says the spot`,
            );
            check(
                (await page.getByRole("link", { name: "Practice this draft" }).count()) >= 1,
                `${what}: offers practice`,
            );
            check(
                (await page.getByRole("button", { name: "Open the draft" }).count()) === 0,
                `${what}: no button to a draft it can't follow`,
            );
            check((await page.getByText(CREDIT).count()) === 1, `${what}: Yahoo is credited once`);
            check(
                (await page.getByRole("link", { name: "Choose your league" }).count()) === 0 &&
                    (await page.getByText(/In an ESPN league/).count()) === 0,
                `${what}: no call to choose a league or to get ESPN's extension`,
            );
            if (process.env.SHOTS)
                await page.screenshot({
                    path: `${process.env.SHOTS}/yahoo-draft-${name.replace(" ", "")}-${colorScheme}.png`,
                    fullPage: true,
                });
            const found = await pageProblems(page, ".ots-frame", device);
            if (found.length > 0) console.log(found);
            check(found.length === 0, `${what}: no layout or a11y problem`);
            check(
                asked.length === 1 && asked[0].endsWith(`/yahoo/leagues/${ID}/setup`),
                `${what}: one read of the league (${JSON.stringify(asked)})`,
            );
            await context.close();
        }

    for (const [who, saved] of [
        ["a Sleeper league", SLEEPER],
        ["no league", NOBODY],
    ]) {
        const asked = [];
        const { context, page } = await open(browser, base, PHONE, "dark", saved, asked);
        await page.locator(".otd-privacy").waitFor();
        await page.waitForLoadState("networkidle");
        check(asked.length === 0, `${who}: nothing is asked about Yahoo`);
        check((await page.getByText(/Yahoo/).count()) === 0, `${who}: no word of Yahoo`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
