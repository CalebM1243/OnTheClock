// Trade values (#2237, #3009) in a real Chromium: a desktop, a phone and the narrowest phone,
// dark and light. Put players on both sides from the list and by name, a kicker among them,
// see the sums, check the trade, draw the picture, change the league, and open the trade
// check's old address.
//
//   npm run build:dashboard && node tests/e2e/trade-chart.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each step.
import { mkdirSync, mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const NARROW = { ...SMALL_PHONE, viewport: { width: 320, height: 640 } };

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const site = mkdtempSync(join(tmpdir(), "otc-chart-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const json = (body) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
});

// Made-up players, the longest names a list can hold among them.
const NAMES = ["Bartholomew Longfellow-Winterbottom", "Ab Ox", "Cal Dune", "Eli Marsh"];
const PLAYERS = Array.from({ length: 24 }, (_, i) => ({
    playerId: String(i + 1),
    name: i < NAMES.length ? NAMES[i] : `Player ${i + 1}`,
    position: ["QB", "RB", "WR", "TE"][i % 4],
    team: "KC",
    injury: null,
    value: 100 - i * 4,
    change: i % 3 === 0 ? null : i % 3 === 1 ? 5 : -12,
    mine: i === 1,
}));
const CHART = { week: 13, weeksCounted: 4, late: true, projectionsAt: null, players: PLAYERS };
const CHECK = {
    week: 13,
    weeksCounted: 4,
    change: -9,
    withTeam: false,
    give: [],
    get: [],
    dropped: [],
    projectionsAt: null,
    notes: [],
};

const KICKER = { playerId: "900", name: "Long Boot", position: "K", team: "KC" };

async function walk(page, settings, shot) {
    await page.getByText("Most leagues don't trade any more.").waitFor();
    for (const name of [`Give ${NAMES[0]}`, `Get ${NAMES[1]}`, `Get ${NAMES[2]}`])
        await page.getByRole("button", { name }).click();
    await page.getByText("The check says:").waitFor();
    await page.getByLabel("Add a player you give").fill("Long Boot");
    await page.locator(".otk-found button").first().click();
    await page.getByText("1 player not on the chart").waitFor();
    await page.getByRole("button", { name: "Check the trade" }).click();
    await page.getByText("You give more, by 2.3 points a week").waitFor();
    await shot("sides");
    const problems = await pageProblems(page, null, settings);
    await page.getByRole("button", { name: "Share" }).click();
    await page.getByRole("img", { name: /trade values/i }).waitFor();
    await shot("share");
    await page.keyboard.press("Escape");
    // Another league's rules keep the players chosen.
    await page.getByRole("button", { name: "Change", exact: true }).click();
    await page.locator('[data-field="scoring"] select:visible').selectOption("half");
    await page.getByRole("button", { name: `Remove ${NAMES[2]}` }).waitFor();
    await page.getByRole("button", { name: `Remove ${KICKER.name}` }).waitFor();
    // The old address leads here, with the page's own players found again from the address.
    await page.goto(new URL("/app/trade-check/", page.url()).href);
    await page.getByRole("heading", { name: "Trade values" }).waitFor();
    return problems;
}

async function run(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
    const shot = async (step) => {
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `${step}-${device}-${scheme}.png`) });
    };
    try {
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
        await page.route("**/api/v1/trade-chart?**", (route) => route.fulfill(json(CHART)));
        await page.route("**/api/v1/trade-check", (route) => route.fulfill(json(CHECK)));
        await page.route("**/api/v1/keepers/players?**", (route) => route.fulfill(json([KICKER])));
        await page.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        await page.goto(`${base}/app/trade-chart/`);
        problems.push(...(await walk(page, settings, shot)));
    } catch (error) {
        problems.push(error.message.split("\n").slice(0, 6).join(" | "));
    } finally {
        await context.close();
    }
    return problems.map((line) => `${device} ${scheme}: ${line}`);
}

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const problems = [];
        for (const [device, settings] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["320px", NARROW],
        ])
            for (const scheme of ["dark", "light"])
                problems.push(...(await run(browser, base, device, settings, scheme)));
        check(
            problems.length === 0,
            `the trade chart adds up a trade${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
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
        console.error(error);
        process.exit(1);
    });
