// The practice page on laptop screens, in a real Chromium (#994): the big "Draft (advised
// player)" button under the panel must always be the thing a click lands on, however the
// page is scrolled and whatever the screen's height, and on a phone the best pick's reasons
// and that button are both on the first screen (#1429).
//
//   npm run build:dashboard && node tests/e2e/practice-layout.e2e.mjs [screenshot-dir]
//
// Nothing here reaches the internet. The run is stopped after two minutes.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { practicePlayers, practiceState } from "./league-fixture.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const shots = process.argv[2];
const WAIT = 20_000;
const SIZES = [
    [1366, 650],
    [1366, 768],
    [1920, 1080],
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** The stand-in channel's board holds 2 picks, so the page's draft says the same. */
const DRAFT = () => ({
    ...practiceState(),
    slot: 2,
    managerId: "m2",
    picksMade: 2,
    clock: { ...practiceState().clock, pickNo: 3, slot: 2, managerId: "m2" },
});

async function open(browser, base, viewport, yourTurn, extra = {}, state = {}) {
    const page = await browser.newPage({ viewport, ...extra });
    page.setDefaultTimeout(WAIT);
    const picks = [];
    await page.route("**/api/v1/practice/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/players")) return json(route, practicePlayers());
        if (path.endsWith("/pick")) {
            picks.push(route.request().postData());
            return new Promise((done) =>
                setTimeout(() => done(json(route, { ...DRAFT(), yourTurn: false })), 600),
            );
        }
        return json(route, { ...DRAFT(), yourTurn, ...state });
    });
    await page.goto(`${base}/practice/index.html`);
    await page.evaluate((draft) => {
        globalThis.localStorage.setItem("ontheclock.practice.v1", draft);
    }, practiceState().draftId);
    await page.reload();
    await page.locator(".otp-advice .otc-body").waitFor();
    if (yourTurn) await page.locator(".otp-advised button").waitFor();
    return { page, picks };
}

/** What is at the middle of the button, at the page's scroll: the button or not. */
function buttonOnTop(page) {
    return page.evaluate(() => {
        const button = document.querySelector(".otp-advised button");
        const box = button.getBoundingClientRect();
        const at = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        return {
            top: at === button || button.contains(at),
            inside: box.top >= 0 && box.bottom <= globalThis.innerHeight,
            height: Math.round(box.height),
        };
    });
}

async function scrollStops(page) {
    return page.evaluate(() => {
        const end = document.scrollingElement.scrollHeight - globalThis.innerHeight;
        return [0, Math.min(300, end), end];
    });
}

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
});
const { server } = standInServer(recorded, {
    staticDir: join(root, "dist/dashboard"),
    notes: [],
});
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const [width, height] of SIZES) {
        for (const yourTurn of [true, false]) {
            const { page, picks } = await open(browser, base, { width, height }, yourTurn);
            const name = `${width}x${height}, ${yourTurn ? "your turn" : "not your turn"}`;
            if (yourTurn) {
                for (const y of await scrollStops(page)) {
                    await page.evaluate((to) => globalThis.scrollTo(0, to), y);
                    const seen = await buttonOnTop(page);
                    check(
                        seen.top && seen.inside,
                        `${name}, scrolled to ${y}: the button is on top`,
                    );
                }
            } else {
                // Not the person's turn: there is no button (the panel must still fit).
                check((await page.locator(".otp-advised").count()) === 0, `${name}: no button`);
                const panel = await page.evaluate(
                    () => document.querySelector(".otp-advice .otc").getBoundingClientRect().height,
                );
                check(panel <= height, `${name}: the panel is no taller than the screen`);
            }
            if (shots)
                await page.screenshot({
                    path: join(shots, `${width}x${height}-${yourTurn ? "turn" : "wait"}.png`),
                });
            if (yourTurn) {
                await page.evaluate(() => globalThis.scrollTo(0, 300));
                const box = await page.locator(".otp-advised button").boundingBox();
                await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
                await page.waitForFunction(
                    () =>
                        document.querySelector('.otp-advised button[aria-disabled="true"]') !==
                        null,
                );
                const seen = await buttonOnTop(page);
                check(
                    seen.top && seen.inside,
                    `${name}: still on top while the pick is sent (disabled)`,
                );
                await page.waitForFunction(() => document.querySelector(".otp-advised") === null);
                check(picks.length === 1, `${name}: a click on the button drafts the player`);
            }
            await page.close();
        }
    }
    // Two picks in a row: Who lasts is about the next real turn, not the second pick (#3073).
    {
        const pair = recorded.map((message) => {
            if (message.type !== "availability") return message;
            const players = message.report.players.map((p) => ({
                ...p,
                pFollowing: 1,
                pAfter: 0.4,
            }));
            const turn = { picksBeforeNext: 1, picksBeforeFollowing: 1, afterPickNo: 5 };
            return { ...message, report: { ...message.report, ...turn, players } };
        });
        const { server: other } = standInServer(pair, {
            staticDir: join(root, "dist/dashboard"),
            notes: [],
        });
        await new Promise((done) => other.listen(0, "127.0.0.1", done));
        const there = `http://127.0.0.1:${other.address().port}`;
        const { page } = await open(browser, there, { width: 1440, height: 900 }, false);
        await page.getByRole("tab", { name: "Who lasts" }).click();
        const table = page.getByRole("table", { name: /still available/ }).first();
        await table.waitFor();
        const head = await table.getByRole("columnheader").last().innerText();
        check(head === "At 3.01", `two picks in a row: the last column is "${head}"`);
        const text = await table.innerText();
        check(text.includes("40%") && !text.includes("100%"), "with chances for that pick");
        await page.close();
        other.close();
    }
    // A row of the list: picture and name share a middle line, and a wide screen says more
    // beside each name (#2806).
    for (const [width, height] of [
        [1440, 900],
        [1100, 800],
        [390, 844],
    ]) {
        const { page } = await open(browser, base, { width, height }, true);
        await page.locator(".otp-players li").first().waitFor();
        const row = await page.evaluate(() => {
            const li = document.querySelector(".otp-players li");
            const middle = (selector) => {
                const box = li.querySelector(selector).getBoundingClientRect();
                return box.top + box.height / 2;
            };
            const shown = (selector) => (li.querySelector(selector)?.offsetWidth ?? 0) > 0;
            return {
                off: Math.abs(middle(".ot-tap") - middle(".otp-name")),
                columns: [".otp-bye", ".otp-there", ".otc-star"].filter(shown).length,
                head: document.querySelector(".otp-head-row")?.getBoundingClientRect().height ?? 0,
                wide: document.scrollingElement.scrollWidth <= document.documentElement.clientWidth,
            };
        });
        check(row.off <= 1, `${width} px: the picture is level with the name (${row.off} px)`);
        check(
            row.columns === (width >= 1100 ? 3 : 0) && row.head > 10 === width >= 1100 && row.wide,
            `${width} px: the row's columns ${JSON.stringify(row)}`,
        );
        if (shots) await page.screenshot({ path: join(shots, `list-${width}.png`) });
        await page.close();
    }
    // The finished board shows every team of a 12-team draft, the report under it (#2806).
    {
        const viewport = { width: 1440, height: 900 };
        const { page } = await open(browser, base, viewport, false, {}, { complete: true });
        await page.locator(".otp-grid-box").waitFor();
        const end = await page.evaluate(() => {
            const box = document.querySelector(".otp-grid-box");
            const board = document.querySelector(".otp-board").getBoundingClientRect();
            const advice = document.querySelector(".otp-advice").getBoundingClientRect();
            return {
                teams: box.querySelectorAll("thead th").length,
                sideways: box.scrollWidth - box.clientWidth,
                under: advice.top >= board.bottom - 1,
            };
        });
        check(
            end.teams >= 12 && end.sideways <= 0 && end.under,
            `1440 px finished: the whole board, the report under it ${JSON.stringify(end)}`,
        );
        if (shots)
            await page.screenshot({ path: join(shots, "finished-1440.png"), fullPage: true });
        await page.close();
    }
    // "My team" open: the button is still on top.
    {
        const { page } = await open(browser, base, { width: 1366, height: 768 }, true);
        const team = page.getByRole("button", { name: /my team/i }).first();
        if ((await team.count()) > 0) await team.click();
        await page.evaluate(() => globalThis.scrollTo(0, 300));
        const seen = await buttonOnTop(page);
        check(seen.top && seen.inside, "1366x768 with My team open: the button is on top");
        await page.close();
    }
    // A phone: the panel above the board, not sticky, the button right under it.
    {
        const { page } = await open(browser, base, { width: 390, height: 844 }, true);
        const phone = await page.evaluate(() => {
            const advice = document.querySelector(".otp-advice");
            const panel = advice.querySelector(".otc");
            const button = advice.querySelector(".otp-advised");
            return {
                position: globalThis.getComputedStyle(advice).position,
                above:
                    advice.getBoundingClientRect().top <
                    document.querySelector(".otp-board").getBoundingClientRect().top,
                tall: panel.getBoundingClientRect().height <= globalThis.innerHeight,
                under:
                    button.getBoundingClientRect().top >= panel.getBoundingClientRect().bottom - 1,
                wide: document.scrollingElement.scrollWidth <= document.documentElement.clientWidth,
            };
        });
        check(
            phone.position === "static" && phone.above && phone.tall && phone.under && phone.wide,
            `390 px phone: the panel first, the button under it ${JSON.stringify(phone)}`,
        );
        if (shots) await page.screenshot({ path: join(shots, "390x844.png") });
        await page.close();
    }
    // Small phones: every reason of the best pick is inside its box, and the button shows.
    for (const [width, height] of [
        [390, 664],
        [320, 568],
    ]) {
        const { page } = await open(browser, base, { width, height }, true);
        const seen = await page.evaluate(() => {
            const body = document.querySelector(".otp-advice .otc-body").getBoundingClientRect();
            const reasons = document.querySelectorAll(".otp-advice .otc-reasons li");
            const last = reasons[reasons.length - 1]?.getBoundingClientRect();
            const button = document.querySelector(".otp-advised button").getBoundingClientRect();
            return {
                reason: last !== undefined && last.bottom <= body.bottom,
                button: button.top >= 0 && button.bottom <= globalThis.innerHeight,
            };
        });
        check(seen.reason && seen.button, `${width}x${height} ${JSON.stringify(seen)}`);
        if (shots) await page.screenshot({ path: join(shots, `${width}x${height}.png`) });
        await page.close();
    }
    // "Hide advice" from down the page: what stands in the panel's place comes into view.
    {
        const { page } = await open(browser, base, { width: 390, height: 664 }, true);
        await page.getByRole("button", { name: "Hide advice" }).click();
        await page.waitForFunction(() => {
            const box = document.querySelector(".otp-covered")?.getBoundingClientRect();
            return box !== undefined && box.top >= 0 && box.bottom <= globalThis.innerHeight;
        });
        check(true, "390x664: Hide advice shows what took the panel's place");
        await page.close();
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
