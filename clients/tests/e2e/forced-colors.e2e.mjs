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
                        body: new URL(route.request().url()).pathname.endsWith("/stats")
                            ? scoreboard
                            : "{}",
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

            const board = await open(at(dashboard, "/board/index.html"));
            await standsOut(
                board,
                '.otb-views button[aria-pressed="true"]',
                '.otb-views button[aria-pressed="false"]',
                `${colorScheme}: segmented control`,
            );
            await standsOut(
                board,
                '.ots-pages a[aria-current="page"]',
                ".ots-pages a:not([aria-current])",
                `${colorScheme}: page links`,
            );
            await board.close();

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
