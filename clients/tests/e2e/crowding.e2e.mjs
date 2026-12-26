// Nothing on a phone's page crowds or covers its neighbor: things to tap keep 8 px apart,
// words keep off buttons, buttons side by side are one height, and the bar at the bottom
// covers nothing for good (crowding.mjs measures it). Every page of the site and of the
// League page, closed and with its folds open, on the narrowest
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

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const demo = await serve(join(root, "dist/demo"));

const screens = screensOf(site, demo, process.argv[2]);

/** What crowds on one screen, in each of its states. */
async function problemsOf(context, { url, before, act }) {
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
    // And a foot that a bottom bar covers for good, also when the page grows after the
    // first scroll to its end (a late answer): the measuring scrolls there again itself.
    const head = `<!doctype html><meta name="viewport" content="width=device-width">`;
    const bar = `<nav style="position:fixed;inset:auto 0 0;height:60px;background:#000"></nav>`;
    const tall = `${head}<div id="body" style="height:2000px"></div><a href="#">Terms</a>`;
    await page.setContent(`${tall}${bar}`);
    const under = await endProblems(page);
    check(
        under.length === 1 && under[0].startsWith("covered"),
        `it finds a covered foot (${under.join("; ")})`,
    );
    await page.setContent(
        `${tall}<div style="height:60px"></div>${bar}
         <script>addEventListener("scroll", () =>
             setTimeout(() => (document.getElementById("body").style.height = "2040px"), 20),
             { once: true });</script>`,
    );
    const grown = await endProblems(page);
    check(grown.length === 0, `a page that grows as it is measured is clear (${grown.join("; ")})`);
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
