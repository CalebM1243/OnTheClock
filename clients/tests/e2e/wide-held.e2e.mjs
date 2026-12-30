// On a laptop and a wide screen, the rows and centered lines that are not reading text use
// their card's whole width, so totals stand under their headings and messages in the middle
// (#3221). wide.ts holds other paragraphs to 85 characters.
//
//   npm run build:dashboard && node tests/e2e/wide-held.e2e.mjs [screenshot-dir]
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { phone, screensOf, settled } from "./phone-screens.mjs";
import { answers } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const shots = process.argv[2];
if (shots) mkdirSync(shots, { recursive: true });
const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const demo = await serve(join(root, "dist/demo"));
const screens = screensOf(site, demo);

/** Each screen, and the lines on it that must fill their card. */
const WANTED = [
    ["/leaders/", ".onl-total"],
    ["Power rankings", ".otl-power-heads > p:first-child"],
    ["shared recap", ".otx-score"],
    ["/picks/", ".otn-left"],
    // After the season: one sentence with two links in it.
    ["NFL games", ".ots-status"],
];

/** How far each shown match falls short of its parent's width inside its padding. */
const short = (elements) =>
    elements
        .filter((element) => element.getClientRects().length > 0)
        .map((element) => {
            const parent = element.parentElement;
            const style = globalThis.getComputedStyle(parent);
            // Power rankings' two heads stand in two columns of one box.
            const columns = parseInt(style.columnCount, 10) || 1;
            const gap = parseFloat(style.columnGap) || 0;
            const room =
                parent.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
            const inside = (room - gap * (columns - 1)) / columns;
            return Math.round(inside - element.getBoundingClientRect().width);
        });

try {
    for (const width of [1366, 1920]) {
        const context = await phone(browser, { viewport: { width, height: 900 } });
        for (const [name, selector] of WANTED) {
            const screen = screens.find((one) => one.name === name);
            const page = await context.newPage();
            page.setDefaultTimeout(WAIT);
            await (screen.before ?? answers)(page);
            if (selector === ".ots-status")
                await page.route("**/api/v1/nfl/games**", (route) =>
                    route.fulfill({ json: { week: null, scores: false, asOf: null, games: [] } }),
                );
            await page.goto(screen.url);
            await settled(page);
            await screen.act?.(page);
            await page.locator(selector).first().waitFor();
            const by = await page.locator(selector).evaluateAll(short);
            if (selector === ".ots-status") {
                const tall = await page
                    .locator(`${selector} > *`)
                    .evaluateAll((items) => items.length);
                check(tall === 1, `${width}, ${name}: the sentence is one line of items (${tall})`);
            }
            check(
                by.length > 0 && by.every((px) => px <= 1),
                `${width}, ${name}: ${selector} fills its card (short by ${by.join(", ")} px)`,
            );
            if (shots) {
                const file = `${width}-${name.replace(/\W+/g, "-")}.png`;
                await page.screenshot({ path: join(shots, file) });
            }
            await page.close();
        }
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
    demo.close();
}
