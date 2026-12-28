// The Board's filter (issue #2116): the chip on a phone at its narrowest, its sheet in both
// color modes, the count it says, and Back closing it.
//
//   npm run build:dashboard && node tests/e2e/board-filters.e2e.mjs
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

const PLAYERS = Array.from({ length: 24 }, (_, i) => ({
    playerId: `sleeper:${i + 1}`,
    name: `Made Up${i}`,
    position: i % 2 ? "RB" : "WR",
    team: i % 3 ? "KC" : "BUF",
    points: 320 - i * 4,
    value: 160 - i * 4,
    valueRank: i + 1,
    overallTier: 1 + Math.floor(i / 8),
    positionTier: 1 + Math.floor(i / 8),
    adp: i * 2 + 1,
    adpGap: 0,
    label: null,
    adpChange: i % 4 ? null : 5,
    injury: null,
    ...(i % 6 === 2 ? { rookie: true } : {}),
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
        viewport: { width: 320, height: 568 },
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
    await page.getByRole("button", { name: "Filter", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "Filter players" });
    await sheet.getByLabel("Rookies only").check();
    await sheet.getByRole("status").getByText("4 rookies.").waitFor({ state: "attached" });
    const axe = await axeProblems(page, ".otb-sheet");
    check(axe.length === 0, `${colorScheme}: ${JSON.stringify(axe)}`);
    const wide = await page.evaluate(() => document.querySelector(".otb-sheet").scrollWidth);
    check(wide <= 320, `${colorScheme}: the sheet is ${wide}px wide on a 320px phone`);
    await page.goBack();
    await sheet.waitFor({ state: "detached" });
    await page.getByRole("button", { name: "Filter, 1" }).waitFor();
    await page.getByText("4 rookies.").first().waitFor();
    const page_wide = await page.evaluate(() => document.documentElement.scrollWidth);
    check(page_wide <= 320, `${colorScheme}: the page is ${page_wide}px wide on a 320px phone`);
    console.log(`ok    the Board's filter, ${colorScheme}`);
    await page.close();
}

await browser.close();
server.close();
clearTimeout(watchdog);
