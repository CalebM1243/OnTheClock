// The playoff pool page (issue #2221) in Chromium, on a phone (390 and 320 px) and a
// laptop: it passes the layout, size and accessibility checks with clubs and players on
// it, and a player marked as taken stays taken after a reload. Every name is made up.
//
//   npm run build:dashboard && node tests/e2e/playoff-pool.e2e.mjs
//
// Nothing here reaches the internet: every request the page makes is answered here.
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
const site = mkdtempSync(join(tmpdir(), "otc-pool-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));

const CLUBS = ["KC", "BUF", "BAL", "HOU", "PIT", "LAC", "DEN"];
const NAMES = ["Sam Sample", "Christopher Longlastname-Hyphenated", "Dee Fence", "Kim Kicker"];
const POOL = {
    season: 2026,
    status: "open",
    champion: null,
    clubs: CLUBS.flatMap((team, i) =>
        ["AFC", "NFC"].map((conference) => ({
            team: conference === "AFC" ? team : ["DET", "PHI", "LAR", "TB", "MIN", "WAS", "GB"][i],
            conference,
            seed: i + 1,
            out: i === 6,
            gamesLeft: i === 6 ? 0 : 2.4 - i * 0.2,
            divisional: 0.6,
            conferenceFinal: 0.4,
            superBowl: 0.182,
            champion: 0.09 - i * 0.01,
        })),
    ),
    players: Array.from({ length: 24 }, (_, i) => ({
        playerId: String(i + 1),
        name: NAMES[i % 4],
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: CLUBS[i % 6],
        perGame: 24.6 - i,
        games: 8,
        gamesLeft: 2.4,
        expected: 59 - i * 2,
        injury: i === 1 ? "Questionable" : null,
        final: 0.182,
        out: false,
    })),
};

async function answer(page) {
    await page.route("**/api/v1/playoff-pool**", (route) => route.fulfill({ json: POOL }));
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { signedIn: true, google: true, email: "dana@example.com" } }),
    );
    // Player and team pictures: none here.
    await page.route(/sleepercdn|espncdn/, (route) => route.fulfill({ status: 404 }));
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(site);
const url = `http://127.0.0.1:${server.address().port}/app/playoff-pool/`;
const problems = [];
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", NARROW],
        ["laptop", DESKTOP],
    ]) {
        const found = await audit(browser, url, device, null, answer, (page) =>
            page.getByRole("heading", { name: "Best left" }).waitFor(),
        );
        for (const line of found) problems.push(`${name}: ${line}`);
        for (const line of found) console.log(`${name}: ${line}`);
        check(found.length === 0, `${name}: the page passes the layout and accessibility checks`);

        const context = await browser.newContext(device);
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await answer(page);
        await page.goto(url);
        const first = page.getByRole("checkbox").first();
        await first.check();
        await page.reload();
        await page.getByRole("heading", { name: "Best left" }).waitFor();
        check(await first.isChecked(), `${name}: who is taken is still taken after a reload`);
        if (process.env.OTC_SHOTS) {
            await page.waitForTimeout(900);
            await page.screenshot({
                path: `${process.env.OTC_SHOTS}/pool-${device.viewport.width}.png`,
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
