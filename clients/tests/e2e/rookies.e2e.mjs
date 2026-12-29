// The Rookies page (#2146) on made-up players: it fits a 320 px phone and passes the
// accessibility checks in both colors and both orders.
//
//   npm run build:dashboard && node tests/e2e/rookies.e2e.mjs [screenshot-dir]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, pageProblems, serve, still } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const rookie = (n, name, position, more) => ({
    playerId: `sleeper:${n}`,
    name,
    position,
    team: "KC",
    valueRank: n * 14,
    adp: n * 17,
    adpChange: 3,
    points: 190 - n * 9,
    injury: null,
    depth: 2,
    draftRound: 1,
    draftPick: n * 6,
    undrafted: false,
    ...more,
});
const LIST = JSON.stringify({
    season: 2027,
    lastSeason: false,
    teams: 12,
    ppr: 1,
    adpDays: 7,
    depthDate: "2027-08-19",
    players: [
        rookie(1, "Made Up Runner", "RB"),
        rookie(2, "Bartholomew Longlastname-Featherstonehaugh", "WR", { injury: "Questionable" }),
        rookie(3, "Sample Passer", "QB", { depth: null, draftPick: null, undrafted: true }),
    ],
    unnumbered: [
        rookie(4, "Late Arrival", "TE", {
            valueRank: null,
            adp: null,
            adpChange: null,
            points: null,
        }),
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
        ["desktop", 1440, "dark"],
        ["desktop-light", 1440, "light"],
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
        await page.route("**/api/v1/**", (route) => {
            const url = route.request().url();
            const body = url.includes("/api/v1/rookies?")
                ? LIST
                : url.includes("/board/notes")
                  ? "[]"
                  : null;
            return body === null
                ? route.fulfill({ status: 404, body: "" })
                : route.fulfill({ contentType: "application/json", body });
        });
        await page.goto(`${base}rookies/`);
        await page.getByRole("heading", { name: "2027 rookies" }).waitFor();
        for (const order of ["Our rank", width > 800 ? "Average pick" : "Avg pick"]) {
            await page.getByRole("button", { name: new RegExp(`^${order}`) }).click();
            await still(page);
            const problems = await pageProblems(page, ".ots-frame", device);
            check(problems.length === 0, `${name}, ${order}: ${problems.join("; ") || "fine"}`);
            const wide = await page.evaluate(() => globalThis.document.documentElement.scrollWidth);
            check(wide <= width, `${name}, ${order}: nothing runs off the screen (${wide})`);
            if (shots) {
                const file = `rookies-${name}-${order[0]}.png`;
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
