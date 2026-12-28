// The draft grade page (issue #2108) in Chromium, on a phone (390 and 320 px) and a laptop:
// it passes the layout, size and accessibility checks before and after a draft is graded,
// shares a grade, and asks no other address for anything. The league is made up.
//
//   npm run build:dashboard && node tests/e2e/grade.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { mkdtempSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, audit, check, serve } from "./audit.mjs";

const NARROW = { ...SMALL_PHONE, viewport: { width: 320, height: 700 } };

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-grade-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));

const NAMES = [
    "Sunday Scaries",
    "The Waiver Wire Wizards of Westfield",
    "Averylongteamnamewithoutanyspaces",
    "<b>Bench Mob</b>",
    "Punt Intended",
    "Gridiron Gophers",
    "Fourth and Long",
    "Kickers Matter",
];
const GRADES = ["A+", "A", "B+", "B", "B-", "C+", "C", "D"];
const GRADE = {
    season: "2027",
    kind: "snake",
    teams: NAMES.map((name, i) => ({
        place: i + 1,
        name,
        grade: GRADES[i],
        points: 1500,
        winRate: 0.6 - i * 0.02,
        playoffs: 0.8 - i * 0.08,
        lineup: ["QB", "RB", "WR", "TE", "BN"].map((slot) => ({
            slot,
            label: slot,
            leagueRank: i + 1,
            points: 100,
        })),
        players: ["Jahmyr Example", "Christopher Longlastname-Hyphenated"].map((player, j) => ({
            name: player,
            position: "RB",
            nflTeam: "DET",
            playerId: String(j + 1),
            pickNo: j * 8 + i + 1,
            price: null,
        })),
    })),
};

async function answer(page) {
    await page.route("**/api/v1/grade", (route) =>
        route.fulfill({
            json: route.request().method() === "POST" ? GRADE : { season: "2027" },
        }),
    );
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { signedIn: false, google: true, features: ["grade_draft"] } }),
    );
}

async function graded(page) {
    await page
        .getByLabel("Paste your Sleeper draft or league link")
        .fill("https://sleeper.com/draft/nfl/123456789");
    await page.getByRole("button", { name: "Grade it" }).click();
    await page.locator(".otgr-team summary").nth(1).click();
    await page.getByRole("button", { name: "Share this grade" }).first().waitFor();
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(site);
const base = `http://127.0.0.1:${server.address().port}`;
const url = `${base}/app/grade/`;
const problems = [];
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", NARROW],
        ["laptop", DESKTOP],
    ]) {
        for (const [state, act] of [
            ["empty", null],
            ["graded", graded],
        ]) {
            const found = await audit(browser, url, device, null, answer, act);
            for (const line of found) problems.push(`${name} ${state}: ${line}`);
        }
        for (const line of problems.filter((p) => p.startsWith(name))) console.log(line);
        check(
            !problems.some((p) => p.startsWith(name)),
            `${name}: the grade page passes the layout, size and accessibility checks`,
        );

        const context = await browser.newContext(device);
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        const elsewhere = [];
        page.on("request", (request) => {
            const asked = request.url();
            if (!asked.startsWith(base) && !/^(data|blob):/.test(asked)) elsewhere.push(asked);
        });
        await answer(page);
        await page.goto(url);
        await graded(page);
        await page.getByRole("button", { name: "Share this grade" }).first().click();
        await page.getByRole("dialog", { name: "Share this card" }).waitFor();
        await page.getByRole("button", { name: "Save picture" }).waitFor();
        check(
            elsewhere.length === 0,
            `${name}: grading and sharing ask no other address (${elsewhere.join(" ")})`,
        );
        await context.close();
    }
    if (problems.length > 0) throw new Error(`e2e: ${problems.join("\n")}`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
