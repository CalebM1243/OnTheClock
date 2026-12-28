// The sample league (/app/sample/, issue #2533) in a real Chromium: each tab opens on a phone
// and on a laptop with nothing asked of the server and no error words, the browser's saved
// league is left alone, and This week and Lineup pass axe in both looks.
//
//   npm run build:dashboard && node tests/e2e/sample.e2e.mjs
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { axeProblems } from "./audit.mjs";
import { standInServer } from "./server.mjs";

const staticDir = fileURLToPath(new URL("../../dist/dashboard", import.meta.url));
const WAIT = 15_000;
// What the person had saved before they looked at the sample.
const SAVED = {
    "ontheclock.league.v1": JSON.stringify({ leagueId: "900000000000000001", username: "me" }),
    "ontheclock.league.platform.v1": "sleeper",
};
// Each tab by its address, with words that are there once its answers are drawn.
const TABS = [
    ["week", "Do now"],
    ["lineup", "Changes to make"],
    ["waivers", "Claim "],
    ["trade", "You give"],
    ["standings", "Your place"],
    ["power", "Power rankings after week 9"],
    ["odds", "Playoff chances"],
    ["week-recap", "The other games"],
    ["league-history", "Champions"],
    ["lineup/both", "Sunday Scaries"],
];
const BAD =
    /Not in the sample|couldn.t|didn.t load|wasn.t found|Try again|Sign in|sign-in has ended/i;

const server = standInServer([], { staticDir }).server;
await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({
    executablePath: process.env.OTC_CHROMIUM || undefined,
});
const stop = setTimeout(() => process.exit(1), 3 * 60 * 1000);
stop.unref();

async function open(viewport, colorScheme) {
    const context = await browser.newContext({
        viewport,
        colorScheme,
        serviceWorkers: "block",
        // axe is added to the page as a script of its own.
        bypassCSP: true,
    });
    await context.addInitScript((saved) => {
        for (const [key, value] of Object.entries(saved))
            globalThis.localStorage.setItem(key, value);
    }, SAVED);
    const page = await context.newPage();
    const seen = { asked: [], errors: [] };
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    page.on("request", (r) => r.url().includes("/api/v1/") && seen.asked.push(r.url()));
    page.on("pageerror", (e) => seen.errors.push(e.message));
    return { context, page, seen };
}

async function show(page, tab, words) {
    await page.goto(`${base}/sample/index.html?at=${tab}#${tab}`);
    await page.getByText(words).first().waitFor({ timeout: WAIT });
}

try {
    // Two taps from the front page to the sample week.
    {
        // A visitor who has nothing saved.
        const context = await browser.newContext({
            viewport: { width: 390, height: 844 },
            serviceWorkers: "block",
        });
        const page = await context.newPage();
        await page.goto(`${base}/index.html`);
        await page.getByRole("button", { name: "See a sample league" }).click();
        await page.getByRole("link", { name: "Walk through this league" }).click();
        // The stand-in server has no folder pages; the address is what is checked.
        await page.waitForURL(/\/sample\/$/, { timeout: WAIT });
        await context.close();
    }
    for (const [name, viewport] of [
        ["phone", { width: 390, height: 844 }],
        ["laptop", { width: 1366, height: 768 }],
    ]) {
        const { context, page, seen } = await open(viewport, "dark");
        for (const [tab, words] of TABS) {
            await show(page, tab, words);
            const text = await page.locator("#app").innerText();
            assert.ok(!BAD.test(text), `${name} ${tab}: ${BAD.exec(text)?.[0]}`);
            assert.ok(text.includes("This is a sample league"), `${name} ${tab}: no bar`);
            const wide = await page.evaluate(
                () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
            );
            assert.ok(wide <= 0, `${name} ${tab}: ${wide} px wider than the screen`);
        }
        await show(page, "week", "Do now");
        await page.getByRole("button", { name: "More", exact: true }).click();
        const more = page.locator(".otl-menu");
        await more.waitFor({ timeout: WAIT });
        assert.equal(await more.getByText("Rivalries").count(), 0, "a page the sample lacks");
        const kept = await page.evaluate(() => ({ ...globalThis.localStorage }));
        for (const [key, value] of Object.entries(SAVED))
            assert.equal(kept[key], value, `${name}: ${key} changed`);
        assert.deepEqual(
            Object.keys(kept)
                .filter((key) => key.startsWith("ontheclock.league"))
                .sort(),
            Object.keys(SAVED).sort(),
        );
        assert.deepEqual(seen, { asked: [], errors: [] }, name);
        await context.close();
        console.log(`${name}: ${TABS.length} tabs`);
    }
    for (const look of ["light", "dark"]) {
        const { context, page } = await open({ width: 390, height: 844 }, look);
        for (const [tab, words] of TABS.slice(0, 2)) {
            await show(page, tab, words);
            assert.deepEqual(await axeProblems(page), [], `${look} ${tab}`);
        }
        await context.close();
    }
    console.log("sample league: passed");
} finally {
    await browser.close();
    server.close();
}
