// The text follows the size a person asks their phone or browser for (#1018): twice as big on
// every page, on two phones, nothing runs off the side, is cut off, stands on other words,
// leaves its card or is squeezed to a few letters a line. The narrow phone is looked at a third
// bigger too, before any layout has given way. At the default size the unit is 1 px.
//
//   npm run build:dashboard && npm run build:demo && node tests/e2e/large-text.e2e.mjs [page]
//
// `page` picks some while working on a fault ("Lineup").
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { PHONES, openFolds, phone, screensOf, settled } from "./phone-screens.mjs";
import { textProblems } from "./text-audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const AT_ONCE = 4;
// A long name ends in dots at any size; the rest of the kinds count.
const KINDS = /drawn over|sticks out of|squeezed to|cut off/;
const SHOTS = process.env.OTC_SHOTS;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after four minutes, giving up");
    process.exit(2);
}, 240_000);

/** The browser's own font size, which every size of the site follows. In the demo the panel
 * stands alone and sets no unit, so what the site's pages give it is set here. */
const grow = (page, panel, times = 2) =>
    page.evaluate(
        ([panel, times]) => {
            document.documentElement.style.fontSize = `${times * 100}%`;
            const box = panel && document.querySelector(".otc");
            if (box) {
                box.style.setProperty("--otc-u", `${times}px`);
                box.style.overflowY = "auto";
            }
        },
        [panel === true, times],
    );

/** How much bigger the text is on a phone, one after the other on the same opened page. */
const timesOn = (width) => (width === "320 px" ? [1.35, 2] : [2]);
/** The size in a fault's line. */
const sized = (width, times) => (times === 2 ? width : `${width} at ${times * 100}%`);

/** What large text breaks on the page as it stands. */
async function broken(page) {
    const wide = await page.evaluate(() => {
        const screen = globalThis.screen.width;
        const over = document.scrollingElement.scrollWidth - screen;
        return over > 0 ? `the page is ${over} px too wide` : null;
    });
    const words = (await textProblems(page)).filter((line) => KINDS.test(line));
    return wide === null ? words : [wide, ...words];
}

/** Its lines, each with the size it is of. */
async function problemsOf(context, { name, url, before, act, panel }, width) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    try {
        await before?.(page);
        await page.goto(url);
        // What `act` presses is waited for by itself.
        if (act === undefined) await settled(page);
        else await act(page);
        const lines = new Set();
        const look = async (times, folds) => {
            const size = sized(width, times);
            for (const line of await broken(page)) lines.add(`${size}, ${name}: ${folds}${line}`);
        };
        for (const times of timesOn(width)) {
            await grow(page, panel, times);
            await settled(page);
            if (SHOTS)
                await page.screenshot({
                    path: join(SHOTS, `${sized(width, times)}-${name.replaceAll(/\W+/g, "-")}.png`),
                    fullPage: true,
                });
            await look(times, "");
        }
        await openFolds(page);
        for (const [i, times] of timesOn(width).reverse().entries()) {
            // The first is the size the page already has.
            if (i > 0) {
                await grow(page, panel, times);
                await settled(page);
            }
            await look(times, "folds open: ");
        }
        return [...lines];
    } finally {
        await page.close();
    }
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const demo = await serve(join(root, "dist/demo"));
const screens = screensOf(site, demo, process.argv[2]);

try {
    // It finds what it is for: the unit is 1 px as a page opens and doubles with the browser's
    // font size, and words in a box that is too narrow for them are told of.
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    await page.goto(screensOf(site, demo, "/board/")[0].url);
    await settled(page);
    const size = () =>
        page.evaluate(() => globalThis.getComputedStyle(document.querySelector("h1")).fontSize);
    const before = await size();
    await grow(page);
    const after = await size();
    check(
        Number.parseFloat(after) >= 1.4 * Number.parseFloat(before),
        `a heading grows with the text size (${before} to ${after})`,
    );
    await page.setContent(
        '<p class="ots-card" style="width:60px;font:32px Arial">Unbelievable</p>',
    );
    check((await broken(page)).length > 0, "the check finds a seeded fault");
    await context.close();

    const faults = [];
    for (const [width, settings] of Object.entries(PHONES)) {
        const each = await phone(browser, settings);
        const queue = [...screens];
        const work = async () => {
            for (let screen = queue.shift(); screen !== undefined; screen = queue.shift()) {
                const lines = await problemsOf(each, screen, width).catch((error) => [
                    `${width}, ${screen.name}: did not open: ${error.message.split("\n")[0]}`,
                ]);
                faults.push(...lines);
            }
        };
        await Promise.all(Array.from({ length: AT_ONCE }, work));
        await each.close();
    }
    for (const fault of faults) console.error(fault);
    check(faults.length === 0, `larger text fits on ${screens.length} screens`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
    demo.close();
}
