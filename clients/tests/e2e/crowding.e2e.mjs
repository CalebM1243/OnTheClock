// Nothing on a phone's page crowds or covers its neighbor: things to tap keep 8 px apart,
// words keep off buttons, buttons side by side are one height, and the bar at the bottom
// covers nothing for good (crowding.mjs measures it). Every page of the site and of the
// League page, closed, with its folds open and with the site menu open, on the narrowest
// phone and on a common one.
//
//   npm run build:dashboard && npm run build:demo && node tests/e2e/crowding.e2e.mjs [page]
//
// `page` picks some while working on a fault ("Lineup"). Nothing reaches the internet: the
// builds are served from 127.0.0.1 and every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { crowdProblems, endProblems } from "./crowding.mjs";
import { PHONES, openFolds, phone, screensOf, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const AT_ONCE = 4;
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** Opens the site menu: a button, or a fold on the pages without a script. */
async function openMenu(page) {
    await page.evaluate(() => {
        for (const fold of document.querySelectorAll("details")) fold.open = false;
    });
    await page.locator(".ot-sitenav-btn, .site-fold summary").first().click();
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const demo = await serve(join(root, "dist/demo"));

const screens = screensOf(site, demo, process.argv[2]);

/** What crowds on one screen, in each of its states. */
async function problemsOf(context, { url, before, act, panel }) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    try {
        await before?.(page);
        await page.goto(url);
        await settled(page);
        await act?.(page);
        const lines = await crowdProblems(page);
        lines.push(...(await endProblems(page)));
        await openFolds(page);
        lines.push(...(await crowdProblems(page)).map((line) => `folds open: ${line}`));
        if (panel !== true) {
            await openMenu(page);
            lines.push(...(await crowdProblems(page)).map((line) => `menu open: ${line}`));
        }
        return [...new Set(lines)];
    } finally {
        await page.close();
    }
}

try {
    // It finds what it is for: a caption right over a button, and two buttons that touch.
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    await page.setContent(
        `<p style="margin:0;font:16px/16px Arial">Colors</p>
         <button style="height:44px;border:1px solid">Light</button><a href="#"
         style="display:inline-block;height:44px;margin-left:3px;border:1px solid">Dark side</a>`,
    );
    const seeded = await crowdProblems(page);
    check(
        ["crowded", "tight"].every((kind) => seeded.some((line) => line.startsWith(kind))),
        `the check finds seeded faults (${seeded.length})`,
    );
    await context.close();

    const faults = [];
    for (const [width, settings] of Object.entries(PHONES)) {
        const each = await phone(browser, settings);
        const queue = [...screens];
        const work = async () => {
            for (let screen = queue.shift(); screen !== undefined; screen = queue.shift()) {
                const lines = await problemsOf(each, screen).catch((error) => [
                    `did not open: ${error.message.split("\n")[0]}`,
                ]);
                for (const line of lines) faults.push(`${width}, ${screen.name}: ${line}`);
            }
        };
        await Promise.all(Array.from({ length: AT_ONCE }, work));
        await each.close();
    }
    for (const fault of faults) console.error(fault);
    check(faults.length === 0, `nothing crowds on ${screens.length} screens at two widths`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
    demo.close();
}
