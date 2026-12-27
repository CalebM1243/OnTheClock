// The Prep board's long list in a real Chromium: it comes in a piece at a time without the
// page standing still, the whole of it ends up in the page, a jump to a tier lands on it, and
// a second visit asks for the list once, before the page's own code runs (core/early.ts).
//
//   npm run build:dashboard && node tests/e2e/prep-list.e2e.mjs
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-prep-list-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const PLAYERS = 260;
const boardPlayer = (n) => ({
    playerId: `${n}`,
    name: `Player Number${n}`,
    position: ["QB", "RB", "WR", "TE"][n % 4],
    team: "KC",
    points: 400 - n,
    value: 300 - n,
    valueRank: n,
    overallTier: Math.ceil(n / 10),
    positionTier: Math.ceil(n / 40),
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
});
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
    players: Array.from({ length: PLAYERS }, (_, i) => boardPlayer(i + 1)),
};
const json = (body) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
});

/** Opens the board with a key on the device; `lists` collects each request for the list. */
async function open(browser, base, settings) {
    const context = await browser.newContext(settings);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const lists = [];
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
    await page.route("**/api/v1/board/notes", (route) => route.fulfill(json([])));
    await page.route("**/api/v1/board?**", (route) => {
        lists.push(route.request().url());
        return route.fulfill(json(BOARD));
    });
    await page.addInitScript(() => {
        if (globalThis.localStorage.getItem("ontheclock.dashboard.v1") === null)
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
    });
    await page.goto(`${base}/app/board/`);
    await page.locator(".otb-row").first().waitFor();
    return { context, page, lists };
}

const rowsIn = (page) => page.locator(".otb-row").count();

async function phone(browser, base) {
    const { context, page, lists } = await open(browser, base, PHONE);
    try {
        const first = await rowsIn(page);
        check(
            first > 0 && first < PLAYERS,
            `phone: the list shows with its first rows (${first} of ${PLAYERS})`,
        );
        const skipped = await page.evaluate(
            () =>
                globalThis.getComputedStyle(globalThis.document.querySelector(".otb-tier"))
                    .contentVisibility,
        );
        check(skipped === "auto", `phone: a tier off the screen is not laid out (${skipped})`);
        await page.waitForFunction(
            (all) => globalThis.document.querySelectorAll(".otb-row").length === all,
            PLAYERS,
        );
        check(true, `phone: all ${PLAYERS} rows are in the page a moment later`);
        const wide = await page.evaluate(
            () =>
                globalThis.document.documentElement.scrollWidth -
                globalThis.document.documentElement.clientWidth,
        );
        check(wide <= 0, `phone: the page is no wider than the screen (${wide} px over)`);

        // A jump to a tier far down lands on its heading, though the tiers between were
        // never drawn.
        await page.emulateMedia({ reducedMotion: "reduce" });
        await page.getByRole("button", { name: /^Tier 9,/ }).click();
        await page.waitForFunction(() => {
            const head = globalThis.document.getElementById("otb-tier-head-9");
            const top = head?.getBoundingClientRect().top ?? -1;
            return top >= 0 && top < globalThis.innerHeight / 2;
        });
        check(true, "phone: a jump to tier 9 lands on its heading");
        const drawn = await page.evaluate(() => {
            const row = globalThis.document.querySelector("#otb-tier-head-9 ~ .otb-rows .otb-row");
            return row !== null && row.getBoundingClientRect().height >= 60;
        });
        check(drawn, "phone: the tier jumped to is drawn");

        check(
            lists.length === 1,
            `phone: the first visit asks for the list once (${lists.length})`,
        );
        // The second visit: asked for before the page's code, and not again by the page.
        lists.length = 0;
        const early = page.waitForRequest("**/api/v1/board?**");
        await page.reload({ waitUntil: "commit" });
        const request = await early;
        const before = await page.evaluate(
            () => globalThis.document.querySelector(".otb-row") === null,
        );
        check(before, "phone: a second visit asks for the list before the page has drawn it");
        check(
            request.headers().authorization === `Bearer ${"k".repeat(24)}`,
            "phone: the early request carries the key",
        );
        await page.locator(".otb-row").first().waitFor();
        await page.waitForFunction(
            (all) => globalThis.document.querySelectorAll(".otb-row").length === all,
            PLAYERS,
        );
        check(
            lists.length === 1,
            `phone: the second visit asks for the list once (${lists.length})`,
        );
    } finally {
        await context.close();
    }
}

async function desktop(browser, base) {
    const { context, page } = await open(browser, base, DESKTOP);
    try {
        const skipped = await page.evaluate(
            () =>
                globalThis.getComputedStyle(globalThis.document.querySelector(".otb-tier"))
                    .contentVisibility,
        );
        check(skipped === "visible", `desktop: tiers are laid out as before (${skipped})`);
        await page.waitForFunction(
            (all) => globalThis.document.querySelectorAll(".otb-row").length === all,
            PLAYERS,
        );
        check(true, `desktop: all ${PLAYERS} rows are in the page`);
    } finally {
        await context.close();
    }
}

async function main() {
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        await phone(browser, base);
        await desktop(browser, base);
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();
