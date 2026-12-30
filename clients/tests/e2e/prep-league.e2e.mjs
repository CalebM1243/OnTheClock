// "Your league" on the draft prep pages, typed into with real key presses in Chromium: a
// number box keeps what is typed (so "12" is 12, not 20), a setting made on one page is
// found on the next, and a phone shows the first player high on the Prep board.
//
//   npm run build:dashboard && node tests/e2e/prep-league.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const player = (n) => ({
    playerId: `sleeper:${n}`,
    name: `Player ${n}`,
    position: n % 2 ? "WR" : "RB",
    team: "KC",
    valueRank: n,
    value: 100 - n,
    tier: 1 + Math.floor(n / 4),
    adp: n,
    adpGap: 0,
    adpChange: 0,
    label: null,
    injury: null,
    points: 200 - n,
    valueRankOverall: n,
    note: null,
});
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 10,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: Array.from({ length: 14 }, (_, i) => player(i + 1)),
};

async function open(browser, base, device, notes = []) {
    const context = await browser.newContext(device);
    const page = await context.newPage();
    const asked = [];
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        asked.push(url);
        if (url.includes("/board/notes")) return route.fulfill({ json: notes });
        if (url.includes("/board?")) return route.fulfill({ json: BOARD });
        return route.fulfill({ json: [] });
    });
    await page.goto(`${base}/board/`, { waitUntil: "load" });
    await page.locator(".otb-row").first().waitFor({ timeout: WAIT });
    return { context, page, asked };
}

const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    const { context, page, asked } = await open(browser, base, DESKTOP);
    await page.getByRole("button", { name: "Change" }).click();
    const teams = page.getByLabel("Teams");
    await teams.click();
    await teams.press("Control+A");
    await teams.press("Backspace");
    await teams.pressSequentially("12");
    check((await teams.inputValue()) === "12", "typing 12 into Teams leaves 12 in the box");
    await page.getByLabel("TE premium").click();
    await page.getByLabel("TE premium").press("Control+A");
    await page.getByLabel("TE premium").pressSequentially("0.5");
    check((await page.getByLabel("TE premium").inputValue()) === "0.5", "typing 0.5 leaves 0.5");
    const saved = await page.evaluate(() =>
        JSON.parse(globalThis.localStorage.getItem("ontheclock.setup.v1")),
    );
    check(saved.teams === 12 && saved.tePremium === 0.5, "what was typed is what was saved", saved);
    check(
        asked.every((url) => !/teams=(2|20)\b/.test(url)),
        "the board was never asked for 2 or 20 teams on the way",
        asked.filter((url) => url.includes("/board?")),
    );
    // The cheat sheet, opened next, is the same league.
    await page.goto(`${base}/cheatsheet/`, { waitUntil: "load" });
    await page.getByText("12 teams", { exact: false }).first().waitFor({ timeout: WAIT });
    check(true, "the cheat sheet shows the 12-team league set on the board");
    // No lineup box runs out of its own frame and under the next one.
    await page.$$eval("details.cs-fold", (folds) => folds.forEach((fold) => (fold.open = true)));
    for (const width of [360, 390, 1100, 1366, 1440, 1920]) {
        await page.setViewportSize({ width, height: 900 });
        const out = await page.$$eval(".cs-slots label", (boxes) =>
            boxes
                .filter(
                    (b) =>
                        b.querySelector("input").getBoundingClientRect().right >
                        b.getBoundingClientRect().right,
                )
                .map((b) => b.textContent),
        );
        check(
            (await page.locator(".cs-slots label").first().boundingBox()) !== null,
            "the lineup boxes are on the screen",
        );
        check(out.length === 0, `at ${width} px every lineup box holds its number`, out);
    }
    // The practice page, opened next: the same league, and it is what a draft starts with.
    const started = [];
    await page.route("**/api/v1/practice", (route) => {
        if (route.request().method() === "POST") {
            started.push(JSON.parse(route.request().postData() ?? "{}"));
            return route.fulfill({ status: 500, json: { detail: "Not in this test." } });
        }
        return route.fulfill({ json: [] });
    });
    await page.goto(`${base}/practice/`, { waitUntil: "load" });
    await page.getByText("12 teams", { exact: false }).first().waitFor({ timeout: WAIT });
    check(
        (await page.getByLabel("Teams", { exact: true }).count()) <= 1,
        "Practice has no settings form of its own",
    );
    await page.getByRole("button", { name: "Start the practice draft" }).click();
    await page.getByRole("alert").waitFor({ timeout: WAIT });
    check(
        started.length === 1 && started[0].teams === 12 && started[0].tePremium === 0.5,
        "the practice draft starts with the 12 teams and TE premium set on the board",
        started,
    );
    await context.close();

    const kept = [
        { playerId: "sleeper:1", tag: "target", note: "mine", updatedAt: "2026-12-01T00:00:00Z" },
    ];
    const phone = await open(browser, base, PHONE, kept);
    const top = await phone.page
        .locator(".otb-row")
        .first()
        .evaluate((e) => e.getBoundingClientRect().top);
    check(top <= 560, `at 390 px the first player starts at ${Math.round(top)} px (560 or less)`);
    const rows = await phone.page.$$eval(
        ".otb-views button",
        (b) => new Set(b.map((x) => Math.round(x.getBoundingClientRect().top))).size,
    );
    check(rows === 1, "the four board views are on one row");
    // My list: both file buttons are on the phone, tall enough to tap, inside the screen.
    await phone.page.getByRole("button", { name: "My list", exact: true }).click();
    for (const name of ["Save my notes to a file", "Load notes from a file"]) {
        const box = await phone.page.getByRole("button", { name }).boundingBox();
        check(
            box !== null &&
                box.height >= 44 &&
                box.x >= 0 &&
                box.x + box.width <= PHONE.viewport.width,
            `at 390 px "${name}" is 44 px tall and inside the screen`,
            box,
        );
    }
    const wide = await phone.page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    check(!wide, "My list does not scroll sideways on a phone");
    await phone.context.close();

    // Keepers: the league set on the board is the one asked about, and on a phone the
    // list of players to keep starts within 420 px.
    const keepers = await browser.newContext(PHONE);
    const kp = await keepers.newPage();
    await kp.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
    await kp.goto(`${base}/keepers/`, { waitUntil: "load" });
    await kp.getByRole("heading", { name: "Players you may keep" }).waitFor({ timeout: WAIT });
    const line = await kp.locator(".ots-league-line").innerText();
    check(line.includes("10 teams"), "the keeper page shows Your league", line);
    const listTop = await kp
        .getByRole("heading", { name: "Players you may keep" })
        .evaluate((e) => Math.round(e.getBoundingClientRect().top + globalThis.scrollY));
    check(listTop <= 420, `at 390 px "Players you may keep" starts at ${listTop} px (420 or less)`);
    await keepers.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
