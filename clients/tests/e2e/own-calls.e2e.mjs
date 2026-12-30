// The person's own call on a player (issue #3111) in a real browser: made in his view and
// counted at once under it, marked on the Board with both numbers, left out and counted again;
// three whole players still stand on a phone; no accessibility problem, nothing too wide.
//
//   npm run build:dashboard && node tests/e2e/own-calls.e2e.mjs [folder for pictures]
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const site = mkdtempSync(join(tmpdir(), "otc-own-calls-"));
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

/** The server's part: it keeps the calls, and counts them when asked. */
function server() {
    const kept = new Map();
    const TIMES = { much_worse: 0.8, worse: 0.9, same: 1, better: 1.1, much_better: 1.2 };
    const calls = () => ({
        season: "2027",
        open: true,
        most: 40,
        calls: [...kept].map(([playerId, call]) => ({ playerId, call })),
        earlier: null,
    });
    const board = (own) => {
        const players = BOARD.players.map((p) => {
            const call = own ? kept.get(p.playerId) : undefined;
            if (call === undefined) return p;
            const points = (p.points * TIMES[call.better] * (17 - call.misses)) / 17;
            return { ...p, call, listedPoints: p.points, points, value: points - 200 };
        });
        players.sort((a, b) => b.value - a.value);
        return { ...BOARD, players: players.map((p, i) => ({ ...p, valueRank: i + 1 })) };
    };
    return async (route) => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith("/api/v1/own-calls/")) {
            const id = decodeURIComponent(url.pathname.split("/").at(-1));
            const call = route.request().postDataJSON();
            if (call.misses === 0 && call.better === "same") kept.delete(id);
            else kept.set(id, call);
        }
        if (url.pathname.startsWith("/api/v1/own-calls")) return route.fulfill(json(calls()));
        if (url.pathname === "/api/v1/board")
            return route.fulfill(json(board(url.searchParams.get("own_calls") === "true")));
        if (url.pathname === "/api/v1/board/notes") return route.fulfill(json([]));
        return route.fulfill(json({}));
    };
}

async function open(browser, base, settings, text) {
    const context = await browser.newContext({ timezoneId: "America/Chicago", ...settings });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", server());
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
        [SETUP, text],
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

/** Text that runs out of its own box inside the part. */
const cut = (page) =>
    page.evaluate(() =>
        [...globalThis.document.querySelectorAll(".otcl *")]
            .filter((e) => e.children.length === 0 && e.scrollWidth > e.clientWidth + 1)
            .filter((e) => globalThis.getComputedStyle(e).display !== "inline")
            .map((e) => e.textContent),
    );

async function made(browser, base, [name, settings, text]) {
    const { context, page } = await open(browser, base, settings, text);
    const picture = async (part) => {
        const folder = process.argv[2];
        if (folder) await page.screenshot({ path: join(folder, `${name} ${part}.png`) });
    };
    try {
        await page.locator('.ot-tap[data-player="sleeper:3"]').click();
        await page.locator(".otcl summary").click();
        const more = page.getByRole("button", { name: "One game more" });
        for (let i = 0; i < 4; i += 1) await more.click();
        await page.locator(".otcl label", { hasText: "A bit worse" }).click();
        const numbers = (await page.locator(".otcl-numbers").innerText()).replace(/\s+/g, " ");
        check(
            numbers.includes("397 points, RB3") && numbers.includes("273 points, RB"),
            `${name}: both numbers stand at once (${numbers})`,
        );
        // The tile over it is the server's own number, once it is saved.
        await page.locator(".otv-tiles", { hasText: "yours, listed 397" }).waitFor();
        await page.locator(".otcl").scrollIntoViewIfNeeded();
        await picture("view");
        const axe = await axeProblems(page, ".otcl");
        check(axe.length === 0, `${name}: the control has no axe problem ${axe.join("; ")}`);
        const over = await tooWide(page);
        const short = await cut(page);
        check(over <= 0 && short.length === 0, `${name}: it fits (${over} px, ${short})`);
        await page.getByRole("button", { name: "Close" }).click();
        await page.locator("dialog").waitFor({ state: "detached" });
        await page.getByText("Your own call on 1 player counts here.").waitFor();
        await picture("board");
        if (text === undefined && settings === PHONE) {
            const { players } = await whole(page);
            check(players >= 3, `${name}: ${players} whole players under the line`);
        }
        check((await tooWide(page)) <= 0, `${name}: the Board with the line fits`);
        await page.getByRole("button", { name: "Show without" }).click();
        await page.getByText("Your own calls are left out.").waitFor();
        await page.getByRole("button", { name: "Count them" }).click();
        await page.getByText("Your own call on 1 player counts here.").waitFor();
        await page.getByRole("searchbox").first().fill("Number3");
        const badge = page.locator(".otb-call").first();
        check(
            (await badge.textContent()).includes("Yours: 273 (listed 397)"),
            `${name}: his row has the mark and both numbers (${await badge.textContent()})`,
        );
        await badge.scrollIntoViewIfNeeded();
        await picture("row");
        check((await tooWide(page)) <= 0, `${name}: his row fits`);
    } finally {
        await context.close();
    }
}

async function main() {
    const files = await serve(site);
    const base = `http://127.0.0.1:${files.address().port}`;
    const browser = await launchBrowser();
    try {
        for (const one of [
            ["phone", PHONE, undefined],
            ["laptop", LAPTOP, undefined],
            ["320 px", { ...PHONE, viewport: { width: 320, height: 640 } }, undefined],
            ["large text", PHONE, "32px"],
        ])
            await made(browser, base, one);
    } finally {
        await browser.close();
        files.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();
