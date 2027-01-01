// The game weather page (#2145) on a made-up week: it fits a 320 px phone and passes the
// accessibility checks in both colors and both orders.
//
//   npm run build:dashboard && node tests/e2e/outlook.e2e.mjs [screenshot-dir]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const game = (away, home, hours, more) => ({
    away,
    home,
    kickoff: new Date(Date.UTC(2027, 9, 3, 17 + hours)).toISOString(),
    stadium: "A Made Up Stadium With A Long Name",
    city: "Buffalo",
    roof: "outdoors",
    sky: "ready",
    forecastFrom: null,
    rainMm: 0,
    tempF: 61,
    rain: false,
    counted: false,
    awayPoints: 20.5,
    homePoints: 23.5,
    ...more,
});
const WEEK = JSON.stringify({
    season: 2027,
    week: 5,
    linesReadAt: "2027-10-03T12:00:00Z",
    games: [
        game("MIA", "BUF", 0, { rain: true, rainMm: 2.4, counted: true }),
        game("DET", "MIN", 0, { roof: "dome", sky: "indoors", stadium: null, city: null }),
        game("NYJ", "NE", 3, { sky: "later", forecastFrom: "2027-10-01T23:00:00Z" }),
        game("KC", "DEN", 7, { sky: "nowhere", awayPoints: null, homePoints: null }),
    ],
});

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${files.address().port}/`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const [name, width, colorScheme] of [
        ["small", 320, "dark"],
        ["phone", 390, "light"],
        ["desktop", 1200, "dark"],
    ]) {
        const device =
            width > 800
                ? { viewport: { width, height: 900 } }
                : { ...PHONE, viewport: { width, height: 700 } };
        const context = await contextWithStore(browser, { ...device, colorScheme });
        context.setDefaultTimeout(WAIT);
        await context.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        const page = await context.newPage();
        await page.route("**/api/v1/nfl/outlook", (route) =>
            route.fulfill({ contentType: "application/json", body: WEEK }),
        );
        await page.goto(`${base}outlook/`);
        await page.getByRole("heading", { name: "Week 5" }).waitFor();
        for (const order of ["By kickoff", "Most expected points"]) {
            await page.getByRole("button", { name: order }).click();
            await still(page);
            const problems = await pageProblems(page, ".oto", device);
            check(problems.length === 0, `${name}, ${order}: ${problems.join("; ") || "fine"}`);
            const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
            check(wide <= width, `${name}, ${order}: nothing runs off the screen (${wide})`);
            if (shots) {
                const file = `outlook-${name}-${order[0]}.png`;
                await page.screenshot({ path: join(shots, file), fullPage: true });
            }
        }
        await context.close();
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}
