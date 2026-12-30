// One tap fills My plan (#3151), with a made-up league: an empty plan on the Board takes the
// first six rounds, and the draft night card then shows them.
//
//   npm run build:dashboard && node tests/e2e/fill-plan.e2e.mjs [screenshot-dir]
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";
import { PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const shots = process.argv[2];
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
/** The players of the made-up first six rounds, three a round. */
const NAMES = "Ann Early,Bo Middle,Cy Late,Dee Swift,Eli Stone,Fay Brook".split(",");
const took = (round, n) => ({
    pickNo: (round - 1) * 12 + 5,
    round,
    playerId: String(round * 10 + n),
    name: `${NAMES[round - 1]} ${["I", "II", "III"][n]}`,
    position: ["RB", "WR", "TE"][n],
    nflTeam: "KC",
});
const TOKEN = "e2e-token-0123456789";
/** One open draft, the recorded messages' one. */
const MINE = {
    feeds: [
        {
            feedId: `espn-${"e".repeat(32)}`,
            leagueName: "Work League",
            teams: 12,
            slot: 2,
            picks: 1,
        },
    ],
};
const PLAYED = {
    state: "done",
    done: 3,
    total: 3,
    rounds: 6,
    runs: [0, 1, 2].map((n) => ({ picks: [1, 2, 3, 4, 5, 6].map((r) => took(r, n)) })),
};
const BOARD = {
    season: "2027",
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    unread: false,
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: [],
};
const SETUP = {
    source: { kind: "espn", id: "4242", name: "Made-Up League" },
    platform: "espn",
    teams: 12,
    scoring: "ppr",
    scoringChecked: true,
    settingsRead: true,
    tePremium: 0,
    passTd: 4,
    formatRead: true,
    auction: false,
    budget: 200,
    slot: 5,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
    defenders: 0,
};

let saved = { rounds: [] };

async function open(browser, device, colorScheme, width) {
    const context = await contextWithStore(browser, { ...device, colorScheme });
    context.setDefaultTimeout(WAIT);
    await context.addInitScript((setup) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        globalThis.localStorage.setItem("ontheclock.setup.v1", JSON.stringify(setup));
    }, SETUP);
    const page = await context.newPage();
    // Nothing leaves the test: no pictures are fetched.
    await page.route(/^https:\/\/(sleepercdn\.com|a\.espncdn\.com)\//, (route) => route.abort());
    await page.route("**/api/v1/board?**", (route) => route.fulfill({ json: BOARD }));
    await page.route("**/api/v1/board/notes", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/v1/practice/espn-leagues", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/v1/practice/first-rounds", (route) => route.fulfill({ json: PLAYED }));
    await page.route("**/api/v1/plans/*", (route) => {
        if (route.request().method() === "PUT") saved = route.request().postDataJSON();
        return route.fulfill({ json: { ...saved, updatedAt: "2027-08-20T12:00:00Z" } });
    });
    await page.goto(`${base}board/#my-plan`);
    const start = page.getByRole("button", { name: "Start from my first six rounds" });
    await start.waitFor();
    await still(page);
    const card = page.locator("[aria-labelledby=otbp-title]");
    if (shots) await card.screenshot({ path: join(shots, `start-${width}-${colorScheme}.png`) });
    await start.click();
    await page.getByText("Added 18 players to 6 rounds.").waitFor();
    await page.getByRole("button", { name: /^Round 7\b.*Add$/ }).waitFor();
    await still(page);
    const problems = await pageProblems(page, "[aria-labelledby=otbp-title]", device);
    check(problems.length === 0, `${width}, ${colorScheme}: ${problems.join("; ") || "fine"}`);
    const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
    check(wide <= width, `${width}: nothing runs off the screen (${wide})`);
    if (shots) await card.screenshot({ path: join(shots, `filled-${width}-${colorScheme}.png`) });
    return context;
}

/** The draft being followed, whose card shows the round's plan. */
async function draftNight(browser, device = PHONE) {
    const { server } = standInServer(recorded, {
        staticDir: dashboard,
        mine: { body: MINE, token: TOKEN },
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const context = await contextWithStore(browser, device);
    context.setDefaultTimeout(WAIT);
    await context.addInitScript((token) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token, draftId: null, slots: {} }),
        );
    }, TOKEN);
    const page = await context.newPage();
    await page.route("**/api/v1/plans/*", (route) =>
        route.fulfill({ json: { ...saved, updatedAt: "2027-08-20T12:00:00Z" } }),
    );
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.getByRole("button", { name: /Work League/ }).click();
    const card = page.getByRole("region", { name: "Your plan" });
    await card.waitFor();
    // A short screen starts folded to the one line, so the advice stays in sight (#3216).
    if (device.viewport.height <= 700) {
        const line = card.getByRole("button", { name: /^Your plan: .+ next$/ });
        await line.waitFor();
        check((await line.getAttribute("aria-expanded")) === "false", "it starts folded");
        if (shots) await page.screenshot({ path: join(shots, "draft-night-short.png") });
        await context.close();
        server.close();
        server.closeAllConnections();
        return;
    }
    const text = await card.innerText();
    check(/(Ann|Bo|Cy|Dee|Eli|Fay) /.test(text), `the draft night card shows the plan: ${text}`);
    if (shots) await card.screenshot({ path: join(shots, "draft-night.png") });
    await context.close();
    server.close();
    server.closeAllConnections();
}

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(dashboard);
const base = `http://127.0.0.1:${files.address().port}/`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const [width, colorScheme] of [
        [390, "light"],
        [390, "dark"],
        [1440, "light"],
        [1440, "dark"],
    ]) {
        saved = { rounds: [] };
        const device =
            width > 800
                ? { viewport: { width, height: 900 } }
                : { ...PHONE, viewport: { width, height: 844 } };
        const context = await open(browser, device, colorScheme, width);
        await context.close();
    }
    await draftNight(browser);
    await draftNight(browser, { ...PHONE, viewport: { width: 390, height: 664 } });
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}
