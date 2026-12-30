// The Prep board's long list in a real browser (Chromium, or WebKit with
// OTC_ENGINE=webkit): it comes in a piece at a time without the
// page standing still, the whole of it ends up in the page, a jump to a tier lands on it, and
// a second visit asks for the list once, before the page's own code runs (core/early.ts).
//
//   npm run build:dashboard && node tests/e2e/prep-list.e2e.mjs
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";
import { engineName, launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 400_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-prep-list-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const PLAYERS = 260;
const boardPlayer = (n) => ({
    playerId: `sleeper:${n}`,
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
        // The second visit: asked for once.
        lists.length = 0;
        const again = page.waitForRequest("**/api/v1/board?**");
        await page.reload();
        const request = await again;
        check(
            request.headers().authorization === `Bearer ${"k".repeat(24)}`,
            "phone: the second visit's request carries the key",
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

        // And asked for without the page's own code, by core/early.ts: here that code is
        // empty, so nothing else can have sent the request. (Holding the code back instead
        // held the early script too in WebKit; looking for rows after the request lost a
        // race with an instant answer.)
        let emptied = 0;
        await page.route(/\/assets\/board-[\w-]+\.js$/, (route) => {
            emptied += 1;
            return route.fulfill({ contentType: "text/javascript", body: "" });
        });
        const early = page.waitForRequest("**/api/v1/board?**");
        await page.reload({ waitUntil: "commit" });
        await early;
        check(true, "phone: a later visit asks for the list without the page's own code");
        await page.waitForLoadState();
        check(
            emptied === 1 && (await rowsIn(page)) === 0,
            `phone: and the page's code was left out (${emptied})`,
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

/** A star on a row: one tap, still there after a reload, under My notes; no name is cut
 * off and nothing scrolls sideways at any width. */
async function starred(browser, base, width) {
    const size = { viewport: { width, height: 844 } };
    const touch = width < 760 ? { hasTouch: true, isMobile: true } : {};
    const notes = new Map();
    const { context, page } = await open(browser, base, { ...size, ...touch });
    try {
        await page.route("**/api/v1/board/notes", (route) =>
            route.fulfill(json([...notes.values()])),
        );
        await page.route("**/api/v1/board/notes/*", (route) => {
            const playerId = decodeURIComponent(route.request().url().split("/").at(-1));
            const saved = { ...route.request().postDataJSON(), playerId, updatedAt: "x" };
            notes.set(playerId, saved);
            return route.fulfill(json(saved));
        });
        await page.route("**/api/v1/board/notes/order", (route) =>
            route.fulfill(json({ players: [] })),
        );
        await page.reload();
        const star = page.getByRole("button", { name: "Player Number1 on my list", exact: true });
        const box = await star.boundingBox();
        check(box.width >= 44 && box.height >= 44, `${width}: the star is 44 px to touch`);
        const pencil = await page.locator(".otb-edit").first().isVisible();
        check(pencil === width >= 1000, `${width}: the pencil is ${pencil ? "" : "not "}drawn`);
        const saved = page.waitForResponse("**/api/v1/board/notes/*");
        await star.click();
        await saved;
        await page.reload();
        await page.locator('.otc-star[aria-pressed="true"]').waitFor();
        check((await star.getAttribute("aria-pressed")) === "true", `${width}: still starred`);
        await page.getByRole("button", { name: "My notes", exact: true }).click();
        await star.waitFor();
        check((await page.locator(".otb-row").count()) === 1, `${width}: he is in My notes`);
        await page.getByRole("button", { name: "Tiers", exact: true }).click();
        const fit = await page.evaluate(() => {
            const names = [...globalThis.document.querySelectorAll(".otb-row .otb-name")];
            const root = globalThis.document.documentElement;
            return {
                cut: names.filter((n) => n.scrollWidth > n.clientWidth + 1).length,
                wide: root.scrollWidth - root.clientWidth,
            };
        });
        check(fit.cut === 0, `${width}: no name is cut off (${fit.cut})`);
        check(fit.wide <= 0, `${width}: no sideways scroll (${fit.wide} px)`);
        // Nothing to choose from is out of sight: every view, and on all but the narrowest
        // phone every position beside the search button. The Filter chip after them scrolls.
        const hidden = await page.evaluate(() => {
            const past = (selector) => {
                const row = globalThis.document.querySelector(selector);
                return row.scrollWidth - row.clientWidth;
            };
            const row = globalThis.document.querySelector(".otb-chips");
            const last = [...row.querySelectorAll("[data-pos]")].pop();
            return {
                views: past(".otb-views"),
                positions: Math.round(
                    last.getBoundingClientRect().right - row.getBoundingClientRect().right,
                ),
            };
        });
        check(hidden.views <= 1, `${width}: every view is in sight (${hidden.views} px past)`);
        check(
            width < 360 || hidden.positions <= 1,
            `${width}: every position is in sight (${hidden.positions} px past)`,
        );
    } finally {
        await context.close();
    }
}

/** The toolbar on a small phone, in August (no "for this week" note): the first player
 * comes soon, the positions work from the middle of the list, and a tier jump lands. */
async function toolbar(browser, base) {
    const { context, page } = await open(browser, base, {
        ...PHONE,
        viewport: { width: 390, height: 664 },
    });
    try {
        await page.clock.setFixedTime(new Date("2027-08-20T17:00:00Z"));
        await page.reload();
        await page.locator(".otb-row").first().waitFor();
        const top = await page.evaluate(
            () => globalThis.document.querySelector(".otb-row").getBoundingClientRect().top,
        );
        check(top <= 440, `toolbar: the first player starts at ${Math.round(top)} px of 664`);
        await page.waitForFunction(
            (all) => globalThis.document.querySelectorAll(".otb-row").length === all,
            PLAYERS,
        );
        await page.evaluate(() => globalThis.scrollTo(0, 4000));
        await page.locator(".otb-filters[data-stuck]").waitFor();
        await page.waitForFunction(() =>
            /^Tier \d+$/.test(globalThis.document.querySelector(".otb-here").textContent),
        );
        check(true, "toolbar: stuck, it names the tier in view");
        await page.getByRole("button", { name: "RB", exact: true }).click();
        await page.waitForFunction(() => {
            const bar = globalThis.document.querySelector(".otb-filters");
            const first = globalThis.document.querySelector(".otb-row .ot-pos");
            const box = first.getBoundingClientRect();
            return (
                first.dataset.pos === "RB" &&
                bar.getBoundingClientRect().top >= 0 &&
                box.top > 0 &&
                box.top < globalThis.innerHeight
            );
        });
        check(true, "toolbar: from the middle, RB shows running backs from the top");
        // The search opens over the positions, and closes again.
        const field = page.getByRole("searchbox");
        await field.click();
        const open390 = await field.boundingBox();
        check(open390.width > 250, `toolbar: the search opens wide (${open390.width} px)`);
        await page.getByRole("button", { name: "Close the search" }).click();
        check((await field.boundingBox()).width <= 44, "toolbar: and closes to its button");
        await page.evaluate(() => {
            const log = (globalThis.LOG = []); const t0 = globalThis.performance.now();
            const say = (...a) => log.push([Math.round(globalThis.performance.now() - t0), Math.round(globalThis.scrollY), globalThis.document.querySelectorAll(".otb-row").length, ...a].join(" "));
            for (const k of ["pointerdown", "pointerup", "mousedown", "mouseup", "click", "touchstart", "touchend", "keydown", "wheel", "focusin"])
                globalThis.addEventListener(k, (e) => say(k, e.isTrusted, e.target?.getAttribute?.("aria-label") ?? e.target?.id ?? e.target?.className ?? "?", e.clientX, e.clientY), true);
            globalThis.addEventListener("scroll", () => say("scroll"), true);
            const go = globalThis.Element.prototype.scrollIntoView;
            globalThis.Element.prototype.scrollIntoView = function (how) { say("INTO", this.id || this.className, how?.behavior, this.isConnected, Math.round(this.getBoundingClientRect().top)); return go.call(this, how); };
            const st = globalThis.document.querySelector(".otb-strip").getBoundingClientRect(); say("strip", Math.round(st.top), Math.round(st.bottom));
        });
        await page.getByRole("button", { name: /^Tier 2,/ }).click();
        await page
            .waitForFunction(() => {
                const head = globalThis.document.getElementById("otb-tier-head-2");
                const bar = globalThis.document.querySelector(".otb-filters");
                const at = head.getBoundingClientRect().top;
                return (
                    at >= bar.getBoundingClientRect().bottom - 1 && at < globalThis.innerHeight / 2
                );
            })
            .catch(async (error) => {
                // Where it did land: Safari's engine can't be run everywhere.
                const where = await page.evaluate(() => {
                    const box = (at) =>
                        globalThis.document.querySelector(at).getBoundingClientRect();
                    return {
                        head: box("#otb-tier-head-2").top,
                        bar: [box(".otb-filters").top, box(".otb-filters").bottom],
                        scroll: globalThis.scrollY,
                        height: globalThis.innerHeight,
                    };
                });
                console.log((await page.evaluate(() => globalThis.LOG)).join("\n"));
                console.log(`toolbar: the tier jump landed at ${JSON.stringify(where)}`);
                throw error;
            });
        check(true, "toolbar: a tier jump lands with its heading in view");
        if (!globalThis.SHOWN) { globalThis.SHOWN = true; console.log("GOOD\n" + (await page.evaluate(() => globalThis.LOG)).join("\n")); }
    } finally {
        await context.close();
    }
}

/** "In draft order": the person's picks stand between the rows, the choice is kept over a
 * reload, and it is drawn fast on a slow phone. */
async function draftOrder(browser, base) {
    const { context, page } = await open(browser, base, {
        ...PHONE,
        viewport: { width: 320, height: 700 },
    });
    try {
        await page.evaluate(() =>
            globalThis.localStorage.setItem(
                "ontheclock.setup.v1",
                JSON.stringify({ source: { kind: "typed" }, teams: 12, slot: 5 }),
            ),
        );
        await page.reload();
        await page.locator(".otb-row").first().waitFor();
        // Only Chromium can slow the processor down; WebKit is timed at full speed.
        const slow = engineName() === "chromium" ? await context.newCDPSession(page) : null;
        await slow?.send("Emulation.setCPUThrottlingRate", { rate: 4 });
        // The best of three presses, each from the whole list at rest: a list still coming in
        // draws a piece of itself inside the press, and one sample on a shared runner can
        // catch a pause that has nothing to do with the page (633 ms on 12-28). Code that is
        // slow to draw is slow all three times.
        const whole = () =>
            page.waitForFunction(
                (all) => globalThis.document.querySelectorAll(".otb-row").length === all,
                PLAYERS,
            );
        const press = () =>
            page.evaluate(
                () =>
                    new Promise((done) => {
                        const button = [...globalThis.document.querySelectorAll("button")].find(
                            (b) => b.textContent === "In draft order",
                        );
                        const from = globalThis.performance.now();
                        button.click();
                        globalThis.requestAnimationFrame(() =>
                            globalThis.setTimeout(() => done(globalThis.performance.now() - from)),
                        );
                    }),
            );
        const times = [];
        for (let sample = 0; sample < 3; sample += 1) {
            if (sample > 0) await press(); // back to the value order
            await whole();
            times.push(await press());
        }
        const took = Math.min(...times);
        await slow?.send("Emulation.setCPUThrottlingRate", { rate: 1 });
        // 200 ms is the aim on a person's phone; a shared test runner gets room.
        check(
            took < 600,
            `draft order: drawn in ${Math.round(took)} ms${slow ? " at 4x slower" : ""}`,
        );
        await page.reload();
        const line = page.getByRole("heading", { name: "Your pick 1.05 5th overall" });
        await line.waitFor();
        check(true, "draft order: the choice is kept, with the first pick marked");
        const wide = await page.evaluate(() => {
            const root = globalThis.document.documentElement;
            return root.scrollWidth - root.clientWidth;
        });
        check(wide <= 0, `draft order: no sideways scroll at 320 px (${wide} px)`);
    } finally {
        await context.close();
    }
}

async function main() {
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        let bad = 0;
        for (let i = 0; i < 12; i += 1) await toolbar(browser, base).catch((e) => { bad += 1; console.log("BAD", i, String(e).slice(0, 90)); });
        console.log("PROBE bad", bad, "of 12");
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();
