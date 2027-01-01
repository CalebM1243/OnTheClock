// The Board's tier chart (issue #2115): a phone at its narrowest, in both color modes. No
// sideways scroll, no name over its line, the list's players, and the picture draws.
//
//   npm run build:dashboard && node tests/e2e/tier-chart.e2e.mjs
//
// Made-up players; nothing reaches the internet. The whole run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";
import { answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const PLAYERS = Array.from({ length: 46 }, (_, i) => ({
    playerId: `sleeper:${i + 1}`,
    name: i % 7 === 3 ? `Devin Okonkwo-Baptiste ${i}` : `Made Up${i}`,
    position: "RB",
    team: "KC",
    points: 320 - i * 4,
    value: 160 - i * 4,
    valueRank: i + 1,
    overallTier: 1 + Math.floor(i / 8),
    positionTier: 1 + Math.floor(i / 8),
    adp: i % 9 === 4 ? null : i * 2 + 1,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
}));
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: { RB: 150 },
    players: PLAYERS,
};

const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);

for (const colorScheme of ["light", "dark"]) {
    const page = await browser.newPage({
        viewport: { width: 320, height: 640 },
        hasTouch: true,
        isMobile: true,
        colorScheme,
        serviceWorkers: "block",
    });
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.route("**/api/v1/board?**", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(BOARD) }),
    );
    await page.goto(`${base}/app/board/`);
    await page.getByRole("button", { name: "RB", exact: true }).click();
    await page.getByRole("button", { name: "Chart", exact: true }).click();
    await page.getByText("Biggest drop").waitFor();
    const seen = await page.evaluate(() => {
        const over = [...document.querySelectorAll(".otb-chart-row")].filter((row) => {
            const name = row.querySelector(".otb-chart-name").getBoundingClientRect();
            const track = row.querySelector(".otb-chart-track").getBoundingClientRect();
            return name.right > track.left && name.bottom > track.top + 2;
        });
        return {
            wide: document.documentElement.scrollWidth,
            rows: document.querySelectorAll(".otb-chart-row").length,
            over: over.length,
        };
    });
    check(seen.wide <= 320, `${colorScheme}: the chart is ${seen.wide}px wide on a 320px phone`);
    check(seen.rows === 40, `${colorScheme}: ${seen.rows} rows, not 40`);
    check(seen.over === 0, `${colorScheme}: ${seen.over} names run into their line`);
    const axe = await axeProblems(page, ".otb-chart");
    check(axe.length === 0, `${colorScheme}: ${JSON.stringify(axe)}`);
    await page.getByRole("button", { name: "Save as a picture" }).click();
    await page.locator("dialog img").waitFor();
    console.log(`ok    the tier chart, ${colorScheme}`);
    await page.close();
}

await browser.close();
server.close();
clearTimeout(watchdog);
