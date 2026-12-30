// The Board opens on players (issue #3093), measured in a real browser: three whole players
// on a phone and two rows on a laptop, for a snake draft and an auction, with and without
// changes on the person's list; an answer that comes late moves nobody; nothing is wider than
// a small phone or a phone with large text.
//
//   npm run build:dashboard && node tests/e2e/board-top.e2e.mjs
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const site = mkdtempSync(join(tmpdir(), "otc-board-top-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const PHONE = { viewport: { width: 390, height: 760 }, hasTouch: true, isMobile: true };
const LAPTOP = { viewport: { width: 1440, height: 860 } };

/** Two players in the first tier, one of them hurt: the tallest rows there are. */
const player = (n) => ({
    playerId: `sleeper:${n}`,
    name: `Player Number${n}`,
    position: n < 7 ? "RB" : ["QB", "RB", "WR", "TE"][n % 4],
    team: "KC",
    points: 400 - n,
    value: 200 - n,
    valueRank: n,
    overallTier: n <= 2 ? 1 : 1 + Math.ceil(n / 10),
    positionTier: n <= 2 ? 1 : 1 + Math.ceil(n / 10),
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: n === 1 ? "Questionable" : null,
});
const BOARD = {
    season: "2026",
    standsInFor: "2027",
    unread: false,
    source: "madeup",
    teams: 10,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    adpSeason: "2026",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: Array.from({ length: 120 }, (_, i) => player(i + 1)),
};
const change = (n) => ({
    playerId: String(n),
    name: `Player Number${n}`,
    position: "RB",
    team: "KC",
    day: "2026-12-28",
    movedClub: null,
    injury: { before: null, after: "Questionable" },
    place: null,
});
const NOTHING = { since: "2026-12-20", off: false, hasList: true, players: [] };
const CHANGES = { ...NOTHING, players: [change(1), change(2), change(3), change(4)] };
const SETUP = {
    platform: "sleeper",
    teams: 10,
    scoring: "ppr",
    scoringChecked: true,
    settingsRead: true,
    tePremium: 0,
    passTd: 4,
    formatRead: true,
    auction: false,
    budget: 200,
    slot: 5,
    source: { kind: "sleeper", id: "1190000000000000001", name: "Sunday Made-Up League" },
    defenders: 0,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
};
const json = (body) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
});

/** Opens the Board. `since`: what changed on the list. `late`: a promise that answer waits
 * for. `text`: the reader's own text size. */
async function open(browser, base, settings, { since = NOTHING, auction = false, late, text }) {
    const context = await browser.newContext({ timezoneId: "America/Chicago", ...settings });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
    await page.route("**/api/v1/board/notes", (route) => route.fulfill(json([])));
    await page.route("**/api/v1/board/since", async (route) => {
        await late;
        await route.fulfill(json(since));
    });
    await page.route("**/api/v1/board?**", (route) => route.fulfill(json(BOARD)));
    await page.addInitScript(
        ([setup, size]) => {
            const store = globalThis.localStorage;
            store.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            store.setItem("ontheclock.setup.v1", JSON.stringify(setup));
            if (size !== undefined)
                globalThis.document.addEventListener("DOMContentLoaded", () => {
                    globalThis.document.documentElement.style.fontSize = size;
                });
        },
        [{ ...SETUP, auction }, text],
    );
    await page.goto(`${base}/app/board/`);
    await page.locator(".otb-row").first().waitFor();
    return { context, page };
}

/** The players that stand whole between the top of the screen and the bar at its foot. */
const whole = (page) =>
    page.evaluate(() => {
        const doc = globalThis.document;
        const bars = [...doc.querySelectorAll("nav")]
            .filter((nav) => globalThis.getComputedStyle(nav).position === "fixed")
            .map((nav) => nav.getBoundingClientRect().top)
            .filter((top) => top > 200);
        const foot = Math.min(globalThis.innerHeight, ...bars);
        const rows = [...doc.querySelectorAll(".otb-row")]
            .map((row) => row.getBoundingClientRect())
            .filter((row) => row.height > 0 && row.top >= 0 && row.bottom <= foot);
        return { players: rows.length, lines: new Set(rows.map((r) => Math.round(r.top))).size };
    });

const tooWide = (page) =>
    page.evaluate(() => {
        const { scrollWidth, clientWidth } = globalThis.document.documentElement;
        return scrollWidth - clientWidth;
    });

async function measured(browser, base) {
    const cases = [
        ["snake", {}],
        ["snake with changes", { since: CHANGES }],
        ["auction", { auction: true }],
    ];
    for (const [name, asked] of cases)
        for (const [size, settings] of [
            ["phone", PHONE],
            ["laptop", LAPTOP],
        ]) {
            const { context, page } = await open(browser, base, settings, asked);
            try {
                for (const position of ["All", "RB"]) {
                    await page.getByRole("button", { name: position, exact: true }).click();
                    await page.locator(".otb-row").nth(3).waitFor();
                    const { players, lines } = await whole(page);
                    check(
                        size === "phone" ? players >= 3 : lines >= 2,
                        `${size}, ${name}, ${position}: ${players} whole players, ${lines} rows`,
                    );
                }
            } finally {
                await context.close();
            }
        }
}

/** The card over the players on a laptop; its number on My notes when it comes too late. */
async function changes(browser, base) {
    const soon = await open(browser, base, LAPTOP, { since: CHANGES });
    const card = (page) => page.getByRole("region", { name: "Since you last looked" });
    try {
        await card(soon.page).waitFor();
        check(true, "laptop: changes on the list stand over the players");
    } finally {
        await soon.context.close();
    }
    for (const [size, settings] of [
        ["phone", PHONE],
        ["laptop", LAPTOP],
    ]) {
        let come = () => {};
        const late = new Promise((done) => (come = done));
        const { context, page } = await open(browser, base, settings, { since: CHANGES, late });
        try {
            const top = () =>
                page.evaluate(
                    () => globalThis.document.querySelector(".otb-row").getBoundingClientRect().top,
                );
            const before = await top();
            come();
            await page.locator(".otb-news").waitFor();
            const after = await top();
            check(before === after, `${size}: a late answer moves nobody (${before}, ${after})`);
            check(
                (await card(page).count()) === 0,
                `${size}: the late changes are a number on My notes`,
            );
            await page.getByRole("button", { name: /^My notes/ }).click();
            await card(page).waitFor();
            check(true, `${size}: My notes tells them`);
        } finally {
            await context.close();
        }
    }
}

async function narrow(browser, base) {
    const small = { ...PHONE, viewport: { width: 320, height: 640 } };
    for (const [name, settings, text] of [
        ["320 px", small, undefined],
        ["large text", PHONE, "32px"],
        ["large text on a laptop", LAPTOP, "32px"],
    ]) {
        const { context, page } = await open(browser, base, settings, {
            since: CHANGES,
            auction: true,
            text,
        });
        try {
            const over = await tooWide(page);
            check(over <= 0, `${name}: no wider than the screen (${over} px over)`);
        } finally {
            await context.close();
        }
    }
}

async function main() {
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        await measured(browser, base);
        await changes(browser, base);
        await narrow(browser, base);
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();
