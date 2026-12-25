// Windows "Contrast themes" (forced-colors), in a real Chromium, light and dark (#1206):
// the chosen button of each group looks different from the others, and the Stats charts'
// names and numbers can be read, with their legend squares still there.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/forced-colors.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit and the run stops after two minutes.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const scoreboard = readFileSync(
    join(root, "../backend/src/ontheclock/showcase/scoreboard.json"),
    "utf8",
);
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** A made-up board of two tiers, so that the position buttons are shown. */
const board = {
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
    replacement: {},
    players: Array.from({ length: 8 }, (_, i) => ({
        playerId: `sleeper:${i + 1}`,
        name: `Player ${i + 1}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        points: 300 - i,
        value: 120 - i * 3,
        valueRank: i + 1,
        overallTier: i < 4 ? 1 : 2,
        positionTier: 1,
        adp: i + 1,
        adpGap: 0,
        label: null,
        adpChange: null,
        injury: null,
    })),
};
/** What the pages' own server calls get back; anything else is an empty answer. */
function answer(url) {
    const path = new URL(url).pathname;
    if (path.endsWith("/stats")) return scoreboard;
    if (path.endsWith("/board/notes")) return "[]";
    return path.endsWith("/board") ? JSON.stringify(board) : "{}";
}

/** The chosen button's background or border differs from every other button's. */
async function standsOut(page, chosen, others, what) {
    const look = (selector) =>
        page.locator(selector).evaluateAll((elements) =>
            elements
                .filter((element) => element.getBoundingClientRect().width > 0)
                .map((element) => {
                    const s = globalThis.getComputedStyle(element);
                    return `${s.backgroundColor} ${s.borderBottomColor} ${s.borderBottomWidth}`;
                }),
        );
    const [on, off] = [await look(chosen), await look(others)];
    check(on.length > 0 && off.length > 0, `${what}: both kinds of button are on the page`);
    check(
        on.every((a) => off.every((b) => a !== b)),
        `${what}: the chosen one stands out (${on[0]} against ${off[0]})`,
    );
}

/** WCAG contrast of two `rgb(…)` strings. */
function contrast(a, b) {
    const lum = (rgb) => {
        const [r, g, bl] = rgb
            .match(/[\d.]+/g)
            .slice(0, 3)
            .map((v) => {
                const c = Number(v) / 255;
                return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
            });
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
    };
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
}

async function main() {
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"));
    const at = (server, path) => `http://127.0.0.1:${server.address().port}${path}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        for (const colorScheme of ["light", "dark"]) {
            const open = async (url) => {
                const page = await browser.newPage({
                    ...DESKTOP,
                    colorScheme,
                    forcedColors: "active",
                });
                page.setDefaultTimeout(WAIT);
                await page.route("**/api/**", (route) =>
                    route.fulfill({
                        status: 200,
                        contentType: "application/json",
                        body: answer(route.request().url()),
                    }),
                );
                await page.goto(url);
                await page.waitForTimeout(400);
                return page;
            };

            const panel = await open(at(demo, "/index.html?state=mine&frozen=1"));
            await standsOut(
                panel,
                '.otc-tab[aria-selected="true"]',
                '.otc-tab[aria-selected="false"]',
                `${colorScheme}: panel tabs`,
            );
            await panel.close();

            const prep = await open(at(dashboard, "/board/index.html"));
            await standsOut(
                prep,
                '.otb-views button[aria-pressed="true"]',
                '.otb-views button[aria-pressed="false"]',
                `${colorScheme}: segmented control`,
            );
            await standsOut(
                prep,
                '.ots-pages a[aria-current="page"]',
                ".ots-pages a:not([aria-current])",
                `${colorScheme}: page links`,
            );
            // A phone's width: the bar at the bottom marks the page by its address under /app/.
            await prep.setViewportSize({ width: 390, height: 844 });
            await prep.evaluate(() => {
                const place = document.querySelector('.ot-bar a[href="/app/board/"]');
                place.setAttribute("aria-current", "page");
            });
            await standsOut(
                prep,
                '.ot-bar a[aria-current="page"]',
                ".ot-bar a:not([aria-current])",
                `${colorScheme}: the phone's bar`,
            );
            await prep.setViewportSize({ width: 1280, height: 720 });
            await standsOut(
                prep,
                'button.otb-chip[aria-pressed="true"]',
                'button.otb-chip[aria-pressed="false"]',
                `${colorScheme}: position buttons`,
            );
            await prep.close();

            const practice = await open(at(dashboard, "/practice/index.html"));
            await standsOut(
                practice,
                ".ot-seg label:has(input:checked)",
                ".ot-seg label:has(input:not(:checked))",
                `${colorScheme}: practice choices`,
            );
            await practice.close();

            const stats = await open(at(dashboard, "/stats/index.html"));
            await stats.locator(".ots-chart text").first().waitFor();
            const page = await stats.evaluate(
                () => globalThis.getComputedStyle(document.body).backgroundColor,
            );
            const fills = await stats
                .locator(".ots-chart text")
                .evaluateAll((texts) => texts.map((t) => globalThis.getComputedStyle(t).fill));
            const faint = fills.filter((fill) => contrast(fill, page) < 4.5);
            check(
                faint.length === 0,
                `${colorScheme}: ${fills.length} chart words read at 4.5:1 (${faint.length} faint)`,
            );
            const squares = await stats
                .locator(".ots-legend i")
                .evaluateAll((all) =>
                    all.map((i) => globalThis.getComputedStyle(i).backgroundColor),
                );
            check(
                squares.every((color) => !/^rgba\(.*, 0\)$/.test(color)),
                `${colorScheme}: ${squares.length} legend squares keep their color`,
            );
            await stats.close();
        }
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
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
