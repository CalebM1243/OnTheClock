// The NFL playoff bracket page (issue #2222) in Chromium, on a phone (390 and 320 px)
// and a laptop, on last season's answer: it passes the layout, size and accessibility
// checks with a game open, a phone shows one round with a switch, and a laptop shows both
// sides to the middle. The leagues and the person's players are made up.
//
//   npm run build:dashboard && node tests/e2e/nfl-playoffs.e2e.mjs
//
// Nothing here reaches the internet: every request the page makes is answered here.
import { mkdtempSync, readFileSync, symlinkSync } from "node:fs";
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
const site = mkdtempSync(join(tmpdir(), "otc-bracket-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));

const ANSWER = JSON.parse(readFileSync(join(root, "tests/fixtures/nfl-playoffs.json"), "utf8"));
const MINE = {
    failed: false,
    players: [
        { name: "Sam Sample", position: "WR", team: "SEA", leagues: ["Made-up league"] },
        {
            name: "Christopher Longlastname-Hyphenated",
            position: "RB",
            team: "NE",
            leagues: ["Made-up league"],
        },
    ],
};

async function answer(page) {
    await page.route("**/api/v1/nfl/playoffs", (route) => route.fulfill({ json: ANSWER }));
    await page.route("**/api/v1/nfl/playoffs/mine**", (route) => route.fulfill({ json: MINE }));
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { signedIn: true, google: true, email: "dana@example.com" } }),
    );
    // Player and team pictures: none here.
    await page.route(/sleepercdn|espncdn/, (route) => route.fulfill({ status: 404 }));
}

/** The Super Bowl opened, its players and the person's own on the page. */
async function open(page) {
    const final = page.locator('.nb-col[data-round="3"] button');
    await final.waitFor();
    await final.click();
    await page.locator(".nb-players li").first().waitFor();
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(site);
const url = `http://127.0.0.1:${server.address().port}/app/nfl-playoffs/`;
const problems = [];
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", NARROW],
        ["laptop", DESKTOP],
    ]) {
        const wide = name === "laptop";
        const found = await audit(browser, url, device, null, answer, async (page) => {
            // A phone opens on the last round, which is the one to show.
            await open(page);
        });
        for (const line of found) problems.push(`${name}: ${line}`);
        for (const line of found) console.log(`${name}: ${line}`);
        check(found.length === 0, `${name}: the page passes the layout and accessibility checks`);

        const context = await browser.newContext(device);
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await answer(page);
        await page.goto(url);
        await open(page);
        const shown = await page.locator(".nb-col:visible").count();
        check(
            shown === (wide ? 7 : 1),
            `${name}: ${wide ? "both sides to the middle" : "one round"}`,
        );
        if (name === "390 px") {
            const tops = await page
                .locator(".nb-seg button")
                .evaluateAll(
                    (all) => new Set(all.map((one) => one.getBoundingClientRect().top)).size,
                );
            check(tops === 1, `${name}: the four rounds share one line`);
        }
        if (!wide) {
            await page.getByRole("button", { name: "Wild card" }).click();
            check((await page.locator(".nb-col:visible").count()) === 2, `${name}: the switch`);
        }
        if (process.env.OTC_SHOTS) {
            await page.waitForTimeout(900);
            await page.screenshot({
                path: `${process.env.OTC_SHOTS}/bracket-${device.viewport.width}.png`,
                fullPage: true,
            });
        }
        await context.close();
    }
    if (problems.length > 0) throw new Error(`e2e: ${problems.join("\n")}`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
