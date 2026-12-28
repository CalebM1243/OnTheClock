// The handcuffs page as a stranger gets it: drawn into the built HTML, its 32 rows filled
// in as the server does it, read without scripts, and searched with them, at 320, 390 and
// 1366 px, dark and light. Teams are real, players made up. Then as someone signed in with a
// made-up league: "Your running backs" on top.
// Run after `npm run build:dashboard`: `node tests/e2e/handcuffs.e2e.mjs`.
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { axeProblems, layoutProblems, targetProblems } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
let failed = false;
const check = (ok, what, found = "") => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}${ok ? "" : ` ${JSON.stringify(found)}`}`);
    failed ||= !ok;
};

const CODES =
    "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS";
const teams = CODES.split(" ").map((team, i) => ({
    team,
    name: team === "SF" ? "San Francisco 49ers" : `${team} Club`,
    logo: team.toLowerCase(),
    starter: team === "SF" ? "José Núñez Jr." : `Starter Number${i}`,
    backup: `Backup Number${i}`,
}));

/** The built page with its rows in, as `handcuffs/page.py` puts them. */
function filled() {
    const html = readFileSync(join(root, "dist/dashboard/handcuffs/index.html"), "utf8");
    const data = /(<script type="application\/json" id="ot-drawn">)(.*?)(<\/script>)/s;
    const { row } = JSON.parse(data.exec(html)[2]);
    const rows = teams
        .map((t) =>
            row
                .replaceAll("qqq", t.logo)
                .replaceAll("QQQ", t.team)
                .replaceAll("__NAME__", t.name)
                .replaceAll("__STARTER__", t.starter)
                .replaceAll("__BACKUP__", t.backup),
        )
        .join("");
    const listing = { line: "Depth charts as of 24 December 2026.", teams };
    return html
        .replace(data, (_, open, __, close) => open + JSON.stringify(listing) + close)
        .replace(/(<ul class="oth-list"[^>]*>).*?(<\/ul>)/s, (_, a, b) => a + rows + b)
        .replace(/(<p class="oth-date"[^>]*>)/, (open) => open + listing.line);
}

const player = (playerId, name) => ({
    playerId,
    name,
    position: "RB",
    team: null,
    injury: null,
    rosPoints: 0,
});
const side = (teamId, label, mine, players) => ({
    teamId,
    label,
    mine,
    players,
    record: "0-0",
    reserve: [],
    tendency: null,
});
/** A made-up Sleeper league: three of the person's backs, one backup taken by another team. */
const LEAGUE = {
    deadlineAt: null,
    deadlineWeek: null,
    keepsPlayers: false,
    maxPlayers: 16,
    projectionsAt: null,
    week: 5,
    weeklySource: "",
    weeksCounted: 4,
    teams: [
        side("1", "Me", true, [
            player("s01", "ARI Starter"),
            player("s11", "ATL Starter"),
            player("x", "Somebody Else With A Very Long Name"),
        ]),
        side("2", "The Longest Team Name Allowed", false, [player("b1", "ATL Backup")]),
    ],
};
const WITH_IDS = teams.map((t, i) => ({
    ...t,
    starter: `${t.team} Starter`,
    backup: `${t.team} Backup`,
    starterId: null,
    backupId: null,
    starterSleeperId: `s${i}1`,
    backupSleeperId: `b${i}`,
}));

async function signedIn() {
    for (const [width, height, scheme] of [
        [320, 640, "dark"],
        [390, 844, "light"],
        [1366, 768, "dark"],
    ]) {
        const touch = width < 700;
        const context = await browser.newContext({
            viewport: { width, height },
            colorScheme: scheme,
            bypassCSP: true,
            hasTouch: touch,
            isMobile: touch,
            deviceScaleFactor: process.env.OTC_SHOTS ? 2 : 1,
        });
        await serve(context);
        await context.route("**/api/v1/handcuffs", (route) =>
            route.fulfill({ json: { line: "Depth charts as of today.", teams: WITH_IDS } }),
        );
        // Slow enough that the page has drawn before the league is in.
        await context.route("**/trade-league**", async (route) => {
            await new Promise((done) => globalThis.setTimeout(done, 1200));
            await route.fulfill({ json: LEAGUE });
        });
        await context.addInitScript(() => {
            globalThis.shifted = 0;
            new globalThis.PerformanceObserver((list) => {
                for (const entry of list.getEntries()) globalThis.shifted += entry.value;
            }).observe({ type: "layout-shift", buffered: true });
        });
        await context.addInitScript(() => {
            const kept = {
                "ontheclock.dashboard.v1": { token: "k".repeat(24), draftId: null, slots: {} },
                "ontheclock.league.v1": {
                    leagueId: "123456789",
                    username: "someone",
                    name: "Made Up League",
                },
            };
            for (const [key, value] of Object.entries(kept))
                globalThis.localStorage.setItem(key, JSON.stringify(value));
        });
        const page = await context.newPage();
        // A slow phone paints the states in between: a card that is gone for one frame counts.
        const slow = await context.newCDPSession(page);
        await slow.send("Emulation.setCPUThrottlingRate", { rate: 4 });
        await page.goto(url, { waitUntil: "networkidle" });
        const at = `signed in, ${width}px ${scheme}`;
        const card = page.getByRole("region", { name: "Your running backs" });
        await card.waitFor();
        const shifted = await page.evaluate(() => globalThis.shifted);
        check(shifted < 0.1, `${at}: the page stays put when your backs arrive`, shifted);
        check(
            (await card.locator(".oth-mine").count()) === 3 &&
                (await card.getByRole("link", { name: "See him on Waivers" }).count()) === 1,
            `${at}: three backs, the free backup first with a way to him`,
        );
        const wide = await layoutProblems(page, "#app", width);
        check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
        const small = await targetProblems(page, ".ots-page", touch);
        check(small.length === 0, `${at}: taps are big enough`, small);
        const axe = await axeProblems(page, "#app");
        check(axe.length === 0, `${at}: the accessibility check passes`, axe);
        if (process.env.OTC_SHOTS)
            await page.screenshot({
                path: `${process.env.OTC_SHOTS}/yours-${width}-${scheme}.png`,
            });
        await context.close();
    }
}

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/handcuffs/index.html`;
const browser = await launchBrowser();
const serve = (context) =>
    context.route(url, async (route) => {
        const answer = await route.fetch();
        await route.fulfill({ response: answer, body: filled() });
    });
try {
    const plain = await browser.newContext({
        viewport: { width: 390, height: 844 },
        javaScriptEnabled: false,
    });
    await serve(plain);
    let page = await plain.newPage();
    await page.goto(url);
    check(
        (await page.locator(".oth-row").count()) === 32 &&
            (await page.getByRole("searchbox").count()) === 0,
        "with scripts off all 32 teams are there, and no box that could not work",
    );
    await plain.close();

    for (const [width, height, scheme] of [
        [320, 640, "dark"],
        [390, 844, "dark"],
        [390, 844, "light"],
        [1366, 768, "dark"],
        [1366, 768, "light"],
    ]) {
        const touch = width < 700;
        const context = await browser.newContext({
            viewport: { width, height },
            colorScheme: scheme,
            bypassCSP: true, // the accessibility checker is put into the page
            hasTouch: touch,
            isMobile: touch,
            deviceScaleFactor: process.env.OTC_SHOTS ? 2 : 1,
        });
        await serve(context);
        await context.addInitScript(() => {
            globalThis.shifted = 0;
            new globalThis.PerformanceObserver((list) => {
                for (const entry of list.getEntries()) globalThis.shifted += entry.value;
            }).observe({ type: "layout-shift", buffered: true });
        });
        page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        await page.goto(url, { waitUntil: "networkidle" });
        const at = `${width}px ${scheme}`;
        const shifted = await page.evaluate(() => globalThis.shifted);
        check(shifted < 0.01, `${at}: nothing moves when the script takes over`, shifted);
        const wide = await layoutProblems(page, "#app", width);
        check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
        const small = await targetProblems(page, ".ots-page", touch);
        check(small.length === 0, `${at}: taps are big enough`, small);
        const axe = await axeProblems(page, "#app");
        check(axe.length === 0, `${at}: the accessibility check passes`, axe);
        const shot = async (name, fullPage) => {
            if (process.env.OTC_SHOTS)
                await page.screenshot({
                    path: `${process.env.OTC_SHOTS}/${width}-${scheme}${name}.png`,
                    fullPage,
                });
        };
        await shot("", true);
        await shot("-top", false);
        const box = page.getByRole("searchbox", { name: "Find your running back" });
        const place = await box.boundingBox();
        check(place.y + place.height < height, `${at}: the box is on the first screen`, place);
        await box.fill("jose nunez");
        await page.getByRole("status").filter({ hasText: "1 team" }).waitFor();
        const hit = await page.locator(".oth-hits .oth-row").boundingBox();
        check(hit.y + hit.height < height, `${at}: he shows right there`, hit);
        const found = await axeProblems(page, "#app");
        check(found.length === 0, `${at}: still accessible with a result`, found);
        await shot("-found", false);
        await box.fill("zzz");
        await page.locator(".oth-nomatch").waitFor();
        await shot("-none", false);
        await box.fill("");
        check((await page.locator(".oth-hits").count()) === 0, `${at}: cleared, no result left`);
        check((await page.locator(".oth-row").count()) === 32, `${at}: the full list is whole`);
        check(errors.length === 0, `${at}: no errors in the page`, errors);
        await context.close();
    }
    await signedIn();
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
