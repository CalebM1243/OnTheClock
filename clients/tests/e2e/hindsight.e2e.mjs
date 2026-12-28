// The best possible draft page (issue #2149) in Chromium, on a phone (390 and 320 px) and
// a laptop: it passes the layout, size and accessibility checks with a draft's answer on
// it, and makes its picture. Every name is made up.
//
//   npm run build:dashboard && node tests/e2e/hindsight.e2e.mjs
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
const site = mkdtempSync(join(tmpdir(), "otc-hindsight-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));

const NAMES = ["Kept Kimball", "Christopher Longlastname-Hyphenated", "Sam Sample", "Dee Fence"];
const player = (i, name) => ({
    playerId: String(i + 1),
    name,
    position: "RB",
    nflTeam: "DET",
    seasonPoints: 201.4 - i,
});
const BEST = {
    season: "2025",
    teams: 12,
    rounds: 14,
    seat: 4,
    points: 2314.2,
    realPoints: 1900,
    place: 1,
    realPlace: 7,
    margin: 214,
    picks: Array.from({ length: 14 }, (_, i) => ({
        pickNo: i * 12 + 4,
        round: i + 1,
        kept: i === 0,
        real: player(i, NAMES[i % 4]),
        best: player(i % 3 ? i + 40 : i, NAMES[(i + (i % 3 ? 1 : 0)) % 4]),
    })),
};

async function answer(page) {
    await page.route("**/api/v1/rewind", (route) => route.fulfill({ json: ["2025"] }));
    await page.route("**/api/v1/rewind/sleeper/555/hindsight**", (route) =>
        route.fulfill({ json: BEST }),
    );
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { signedIn: true, google: true, email: "dana@example.com" } }),
    );
    // Player and team pictures: none here.
    await page.route(/sleepercdn|espncdn/, (route) => route.fulfill({ status: 404 }));
    await page.addInitScript({
        content: 'localStorage.setItem("ontheclock.rewind.user.v1", "dana")',
    });
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(site);
const base = `http://127.0.0.1:${server.address().port}`;
const url = `${base}/app/hindsight/?draft=555`;
const problems = [];
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", NARROW],
        ["laptop", DESKTOP],
    ]) {
        const found = await audit(browser, url, device, null, answer, (page) =>
            page.getByRole("button", { name: "Share" }).waitFor(),
        );
        for (const line of found) problems.push(`${name}: ${line}`);
        for (const line of found) console.log(`${name}: ${line}`);
        check(found.length === 0, `${name}: the page passes the layout and accessibility checks`);

        const context = await browser.newContext(device);
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await answer(page);
        await page.goto(url);
        await page.getByRole("button", { name: "Share" }).click();
        await page.getByRole("dialog", { name: "Share this card" }).waitFor();
        await page.getByRole("button", { name: "Save picture" }).waitFor();
        check(true, `${name}: the picture is made`);
        if (process.env.OTC_SHOTS && name === "390 px") {
            await page.waitForTimeout(700);
            await page.screenshot({ path: `${process.env.OTC_SHOTS}/share.png` });
            await page.keyboard.press("Escape");
            await page.waitForTimeout(700);
        }
        if (process.env.OTC_SHOTS) {
            const width = device.viewport.width;
            await page.goto(url);
            await page.getByRole("button", { name: "Share" }).waitFor();
            await page.waitForTimeout(900);
            await page.screenshot({ path: `${process.env.OTC_SHOTS}/page-${width}.png` });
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
