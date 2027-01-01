// The Board's positions side by side (issue #2954): at 1440 px one screen holds the top of
// QB, RB, WR and TE with their tiers, the headings stay while the page scrolls, every star
// takes the keyboard, both color modes pass the checker, and a phone has no switch.
//
//   npm run build:dashboard && node tests/e2e/board-side.e2e.mjs [folder for pictures]
//
/* global window, innerHeight -- the functions given to the browser. */
// Made-up players; nothing reaches the internet. The whole run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, axeProblems, check, serve } from "./audit.mjs";
import { answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const pictures = process.argv[2];
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const FIRSTS = ["Ado", "Bram", "Cal", "Dee", "Eli", "Fitz", "Gus", "Hal", "Ike", "Jory"];
const LASTS = ["Arbor", "Brook", "Crane", "Dune", "Ember", "Flint", "Gale", "Hollis", "Ivey"];
const CLUBS = ["KC", "BUF", "DET", "PHI", "SF", "CIN", "MIA", "DAL"];
const POSITIONS = ["RB", "WR", "QB", "RB", "WR", "TE", "WR", "RB", "K", "DEF"];

const own = {};
const PLAYERS = Array.from({ length: 200 }, (_, i) => {
    const position = POSITIONS[i % POSITIONS.length];
    own[position] = (own[position] ?? 0) + 1;
    return {
        playerId: `sleeper:${i + 1}`,
        name: `${FIRSTS[i % 10]} ${LASTS[i % 9]}${i % 17 === 4 ? "-Vanterpool" : ""}`,
        position,
        team: CLUBS[i % CLUBS.length],
        points: 320 - i,
        value: 160 - i,
        valueRank: i + 1,
        overallTier: i === 13 ? 0 : 1 + Math.floor(i / 12),
        positionTier: i === 13 ? 0 : 1 + Math.floor((own[position] - 1) / 5),
        adp: i + 1,
        adpGap: 0,
        label: null,
        adpChange: null,
        injury: i === 13 ? "IR" : i === 6 ? "Questionable" : null,
        bye: 5 + (i % 9),
    };
});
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

async function open(width, height, colorScheme) {
    const page = await browser.newPage({
        viewport: { width, height },
        colorScheme,
        deviceScaleFactor: pictures ? 2 : 1,
        serviceWorkers: "block",
    });
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.route("**/api/v1/board?**", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(BOARD) }),
    );
    await page.goto(`${base}/app/board/`);
    await page.locator(".otb-row").first().waitFor();
    return page;
}

const shoot = async (page, name) => {
    if (pictures) await page.screenshot({ path: join(pictures, `${name}.png`) });
};

for (const colorScheme of ["light", "dark"]) {
    for (const [width, height] of [
        [1100, 800],
        [1440, 900],
        [1920, 1080],
    ]) {
        const page = await open(width, height, colorScheme);
        const at = `${width}px ${colorScheme}`;
        await page.getByRole("button", { name: "Side by side" }).click();
        await page.locator(".otb-side-row").first().waitFor();
        const wide = await page.evaluate(() => document.documentElement.scrollWidth);
        check(wide <= width, `${at}: the page is ${wide}px wide`);
        // Scrolled to the columns, as a person reading them is.
        await page.evaluate(() => {
            const top = document.querySelector(".otb-side").getBoundingClientRect().top;
            const bar = document.querySelector(".otb-filters").getBoundingClientRect().height;
            window.scrollBy(0, top - bar - 4);
        });
        const seen = await page.evaluate(() =>
            [...document.querySelectorAll(".otb-side-col")].slice(0, 4).map((column) => {
                const rows = [...column.querySelectorAll(".otb-side-row")];
                return rows.filter((row) => row.getBoundingClientRect().bottom <= innerHeight)
                    .length;
            }),
        );
        if (width === 1440)
            check(
                seen.length === 4 && seen.every((n) => n >= 12),
                `${at}: players in sight by column: ${seen}`,
            );
        const narrow = await page.evaluate(() =>
            Math.min(
                ...[...document.querySelectorAll(".otb-side-name")].map(
                    (name) => name.getBoundingClientRect().width,
                ),
            ),
        );
        check(narrow >= 40, `${at}: a name has only ${narrow}px`);
        await shoot(page, `side-${width}-${colorScheme}`);
        await page.evaluate(() => window.scrollBy(0, 500));
        const stuck = await page.evaluate(() => {
            const head = document.querySelector(".otb-side-col h3").getBoundingClientRect();
            const bar = document.querySelector(".otb-filters").getBoundingClientRect();
            return { head: head.top, bar: bar.bottom };
        });
        check(
            Math.abs(stuck.head - stuck.bar) <= 4,
            `${at}: the heading is at ${stuck.head}px, under a bar ending at ${stuck.bar}px`,
        );
        // From the top: a row half under the stuck heading reads as a small target.
        await page.evaluate(() => window.scrollTo(0, 0));
        const axe = await axeProblems(page, ".otb-side");
        check(axe.length === 0, `${at}: ${JSON.stringify(axe)}`);
        const star = page.locator(".otb-side .otc-star").first();
        await star.focus();
        await page.keyboard.press("Tab");
        const next = await page.evaluate(() => document.activeElement?.className ?? "");
        check(String(next).includes("ot-tap"), `${at}: Tab from a star went to "${next}"`);
        console.log(`ok    side by side, ${at}, ${seen} players in sight`);
        await page.close();
    }
    const phone = await open(390, 844, colorScheme);
    const offered = await phone.getByRole("button", { name: "Side by side" }).count();
    check(offered === 0, `390px ${colorScheme}: the switch is offered on a phone`);
    await shoot(phone, `phone-390-${colorScheme}`);
    await phone.close();
}

await browser.close();
server.close();
clearTimeout(watchdog);
