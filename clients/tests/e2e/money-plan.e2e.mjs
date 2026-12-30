// The auction money plan (#2119) on a made-up cheat sheet: it fits a 320 px phone, passes the
// accessibility checks in both colors, and the sheet with it prints on one page.
//
// The same plan on the Board (#3002): a player put on a spot there is on the sheet too.
//
//   npm run build:dashboard && node tests/e2e/money-plan.e2e.mjs [screenshot-dir]
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const made = JSON.parse(readFileSync(join(root, "tests/fixtures/sheet-12x16.json"), "utf8"));
/** A made-up auction: the fixture's board with prices that fall off as an auction's do. */
const SHEET = JSON.stringify({
    snapshot: {
        version: 1,
        picksMade: 0,
        context: {
            season: "2027",
            settings: { teams: 12, rounds: 15, draftType: "auction", reversalRound: 0 },
            slotToManagerId: { 1: "m1" },
            tradedPicks: [],
            managers: [],
            roster: {
                slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
                positionLimits: {},
            },
        },
    },
    advice: {
        advice: {
            auction: { budgetLeft: 200, maxBid: 186, options: [] },
            advice: { options: [] },
        },
        projections: {},
    },
    availability: null,
    noOddsBecause: "auction drafts are not predicted yet",
    board: [...made.board]
        .sort((a, b) => b.value - a.value)
        .map((p, i) => ({ ...p, price: Math.max(1, Math.round(62 * Math.exp(-i / 28))) })),
});

/** The same players as the Board has them. */
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: JSON.parse(SHEET).board.map((p, i) => ({
        playerId: p.playerId,
        name: p.name,
        position: p.position,
        team: p.nflTeam,
        points: p.points,
        value: p.value,
        valueRank: i + 1,
        overallTier: 1 + Math.floor(i / 12),
        positionTier: 1 + Math.floor(i / 24),
        adp: i + 1,
        adpGap: 0,
        adpChange: null,
        label: null,
        injury: null,
        bye: null,
    })),
};
const SETUP = {
    source: { kind: "typed" },
    platform: "sleeper",
    teams: 12,
    scoring: "ppr",
    scoringChecked: true,
    settingsRead: true,
    tePremium: 0,
    passTd: 4,
    formatRead: true,
    auction: true,
    budget: 200,
    slot: 0,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
    defenders: 0,
};

/** An account that keeps the plan it is sent. */
async function account(page) {
    let saved = { rounds: [] };
    await page.route("**/api/v1/plans/*", (route) => {
        if (route.request().method() === "PUT") saved = route.request().postDataJSON();
        return route.fulfill({ json: { ...saved, updatedAt: "2027-08-20T12:00:00Z" } });
    });
}

/** My plan on the Board, then the sheet. */
async function planOnBoard(name, device, colorScheme) {
    const width = device.viewport.width;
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
    await page.route("**/api/v1/sheet?*", (route) =>
        route.fulfill({ contentType: "application/json", body: SHEET }),
    );
    await page.route("**/api/v1/board?**", (route) => route.fulfill({ json: BOARD }));
    await page.route("**/api/v1/board/notes", (route) => route.fulfill({ json: [] }));
    await account(page);
    await page.goto(`${base}board/#my-plan`);
    const spot = page.getByRole("listitem", { name: /^RB 1, / });
    await spot.waitFor();
    await spot.locator(".otbp-chip").first().click();
    const wanted = await spot.locator(".otbp-choice strong").first().innerText();
    await page.getByRole("button", { name: /^Take .* from RB 1$/ }).click();
    await page.getByText("$2 left over.").waitFor();
    await still(page);
    const problems = await pageProblems(page, "[aria-labelledby=otbp-title]", device);
    check(problems.length === 0, `${name}, My plan: ${problems.join("; ") || "no problems"}`);
    const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
    check(wide <= width, `${name}, My plan: nothing runs off a ${width} px screen (${wide})`);
    if (shots) await page.screenshot({ path: join(shots, `plan-${name}.png`), fullPage: true });
    await page.goto(`${base}cheatsheet/`);
    await page.getByRole("button", { name: "Make my sheet" }).click();
    const card = page.getByRole("region", { name: /Your money/ });
    await card.getByText(wanted).waitFor();
    check(true, `${name}: ${wanted}, chosen on the Board, is on the sheet`);
    await context.close();
}

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${files.address().port}/`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const [name, width, colorScheme] of [
        ["small", 320, "dark"],
        ["phone", 390, "light"],
        ["desktop", 1200, "dark"],
    ]) {
        const device =
            width > 800
                ? { viewport: { width, height: 900 } }
                : { ...PHONE, viewport: { width, height: 700 } };
        const context = await contextWithStore(browser, { ...device, colorScheme });
        context.setDefaultTimeout(WAIT);
        await context.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        const page = await context.newPage();
        await page.route("**/api/v1/sheet?*", (route) =>
            route.fulfill({ contentType: "application/json", body: SHEET }),
        );
        await account(page);
        await page.goto(`${base}cheatsheet/`);
        await page.getByRole("button", { name: "Make my sheet" }).click();
        const card = page.getByRole("region", { name: /Your money/ });
        await card.waitFor();
        await card.getByRole("button", { name: /^Take .* from RB 1$/ }).click();
        await card.getByText("left over").waitFor();
        await still(page);
        const problems = await pageProblems(page, ".cs-money", device);
        check(problems.length === 0, `${name}: ${problems.join("; ") || "no problems"}`);
        const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
        check(wide <= width, `${name}: nothing runs off a ${width} px screen (${wide})`);
        if (shots) await card.screenshot({ path: join(shots, `money-${name}.png`) });
        if (name === "desktop") {
            const pdf = await page.pdf({ preferCSSPageSize: true });
            const pages = pdf.toString("latin1").match(/\/Type\s*\/Page\b/g)?.length ?? 0;
            check(pages === 1, `the sheet with its plan prints on one page (${pages})`);
            if (shots) {
                await page.emulateMedia({ media: "print" });
                await page.setViewportSize({ width: 740, height: 1000 });
                await page.screenshot({ path: join(shots, "money-print.png"), fullPage: true });
            }
        }
        await context.close();
        await planOnBoard(name, device, colorScheme);
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}
