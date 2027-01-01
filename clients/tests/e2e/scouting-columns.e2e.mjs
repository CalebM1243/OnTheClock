// Scouting's rows (#1970) in a real Chromium: two columns at 1366 px, read down and then
// across in draft order, an opened row growing in its own column; one column on a phone.
//
//   npm run build:dashboard && node tests/e2e/scouting-columns.e2e.mjs [screenshot-dir]
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes.
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const NAMES = [
    "Sunday Scaries",
    "Mud Dogs",
    "Waiver Wolves",
    "Kickoff Kings",
    "Gridiron Geese",
    "Punt Intended",
    "Fourth and Long",
    "The Audibles",
    "Red Zone Rats",
    "Bench Mob",
    "Hail Marys",
    "Snap Judges",
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** A made-up league of twelve from the recorded report, one past draft each. */
function report() {
    const recorded = JSON.parse(
        readFileSync(join(root, "tests/fixtures/scouting-report.json"), "utf8"),
    );
    const [mate] = recorded.leaguemates;
    const habit = (key, value, league) => ({
        ...mate.habits[0],
        key,
        value,
        league,
        text: `${key}: ${value} vs ${league}`,
    });
    const habits = [
        [habit("first_qb", 3, 6.2)],
        [habit("first_te", 9.5, 6.4), habit("adp_gap", 0.9, 0.1)],
        [],
        [habit("first_k", 10, 14)],
    ];
    return {
        ...recorded,
        seasonsRead: ["2026"],
        leaguemates: NAMES.map((teamName, i) => ({
            ...mate,
            managerId: `m${i}`,
            teamName,
            teamSlot: i + 1,
            seasons: 1,
            confidence: "low",
            confidenceText: "1 season: low confidence",
            habits: habits[i % habits.length],
        })),
    };
}

/** Where each row's box is, in the order the rows are read. */
const rows = (page) =>
    page.locator(".osc-mate").evaluateAll((found) =>
        found.map((row) => {
            const box = row.getBoundingClientRect();
            return { x: Math.round(box.x), y: Math.round(box.y), height: box.height };
        }),
    );

async function open(browser, base, context) {
    const page = await browser.newPage(context);
    page.setDefaultTimeout(WAIT);
    await page.route("**/api/v1/**", (route) =>
        route.fulfill({
            status: route.request().url().endsWith("/scouting") ? 200 : 404,
            contentType: "application/json",
            body: JSON.stringify(route.request().url().endsWith("/scouting") ? report() : {}),
        }),
    );
    await page.goto(`${base}/scouting/`);
    await page.evaluate(() => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        store.setItem(
            "ontheclock.setup.v1",
            JSON.stringify({
                source: { kind: "sleeper", id: "1180000000000000001", name: "Sunday League" },
                platform: "sleeper",
                teams: 12,
                scoring: "ppr",
                slot: 4,
                settingsRead: true,
                scoringChecked: true,
            }),
        );
    });
    await page.reload();
    await page.locator(".osc-mate").nth(11).waitFor();
    return page;
}

async function main() {
    check(existsSync(join(root, "dist/dashboard/index.html")), "the dashboard has been built");
    if (shots) mkdirSync(shots, { recursive: true });
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        const laptop = await open(browser, base, { viewport: { width: 1366, height: 900 } });
        // Your own row (spot 4) is open: close it, so both columns start level.
        await laptop.locator("details[open] > summary.osc-row").click();
        const before = await rows(laptop);
        const [left, right] = [before.slice(0, 6), before.slice(6)];
        const column = (of) => new Set(of.map((row) => row.x)).size === 1;
        check(column(left) && column(right) && right[0].x > left[0].x, "two columns");
        check(
            left.every((row, i) => i === 0 || row.y > left[i - 1].y) && right[0].y === left[0].y,
            "draft order runs down the first column, then down the second",
        );
        await laptop.locator("summary.osc-row").first().click();
        const after = await rows(laptop);
        check(after[1].y > before[1].y, "an opened row pushes its own column down");
        check(
            after.slice(6).every((row, i) => row.y === before[6 + i].y),
            "the other column stays where it was",
        );
        if (shots) await laptop.screenshot({ path: join(shots, "laptop.png") });
        await laptop.close();
        const phone = await open(browser, base, PHONE);
        check(column(await rows(phone)), "one column on a phone");
        if (shots) await phone.screenshot({ path: join(shots, "phone.png"), fullPage: true });
        await phone.close();
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error.message);
        process.exit(1);
    });
