// Nothing on a laptop's or a wide screen's page is squeezed, cut or held short: words are not
// squeezed to a letter a line, cut off or drawn over each other, no page is wider than its
// window, and a row or a centered line is not held to a part of its card (from 1200 px,
// site/wide.ts holds every `<p>` to a reading width: one that is a row or centered needs
// `max-width: none`). Every page of the site and of the League page, at two widths.
//
//   npm run build:dashboard && node tests/e2e/laptop-walk.e2e.mjs [page]
//
// `page` picks some while working on a fault ("Lineup"). Nothing reaches the internet: the
// build is served from 127.0.0.1 and every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { phone, screensOf, settled } from "./phone-screens.mjs";
import { textProblems } from "./text-audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SIZES = [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
];
const AT_ONCE = 4;
const watchdog = setTimeout(() => {
    console.error("e2e: still running after 220 seconds, giving up");
    process.exit(2);
}, 220_000);

/** A page wider than its window, and every paragraph that is held short of its place: it is as
 * wide as its own `max-width` allows, room is left over at its right, and it places its words
 * as if it had the whole width (centered, right-aligned, or a row pushed to both ends). */
function layoutProblems(page) {
    return page.evaluate(() => {
        const found = [];
        const extra = document.documentElement.scrollWidth - globalThis.innerWidth;
        if (extra > 1) found.push(`the page is ${extra}px wider than its window`);
        const px = (value) => Number.parseFloat(value) || 0;
        for (const p of document.querySelectorAll("p")) {
            if (!p.checkVisibility()) continue;
            const css = globalThis.getComputedStyle(p);
            const limit = Number.parseFloat(css.maxWidth);
            if (!css.maxWidth.endsWith("px") || limit === 0) continue;
            const box = p.getBoundingClientRect();
            const padding =
                css.boxSizing === "border-box"
                    ? 0
                    : px(css.paddingLeft) + px(css.paddingRight) + 2 * px(css.borderLeftWidth);
            if (Math.abs(box.width - limit - padding) > 1.5) continue;
            const parent = p.parentElement;
            const around = globalThis.getComputedStyle(parent);
            const outer = parent.getBoundingClientRect();
            const before = box.left - outer.left - px(around.paddingLeft);
            const after = outer.right - px(around.paddingRight) - box.right;
            if (after - before < 16) continue;
            const row = css.display.includes("flex") && css.justifyContent === "space-between";
            if (!row && !["center", "right", "end"].includes(css.textAlign)) continue;
            found.push(
                `held: "${p.textContent.trim().slice(0, 40)}" (p.${p.className}) is ` +
                    `${Math.round(box.width)} of ${Math.round(outer.width)}px`,
            );
        }
        return found.slice(0, 4);
    });
}

const problems = async (page) => [...(await textProblems(page)), ...(await layoutProblems(page))];

/** What is wrong on one screen. */
async function problemsOf(context, { url, before, act }) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    try {
        await before?.(page);
        await page.goto(url);
        await settled(page);
        await act?.(page);
        await settled(page);
        return await problems(page);
    } finally {
        await page.close();
    }
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));

// The extension's panel is as wide as it is made, so its screens are not a laptop's.
const screens = screensOf(site, site, process.argv[2]).filter((screen) => !screen.panel);

try {
    // It finds what it is for: a name squeezed to a letter a line, and a total held short.
    const context = await phone(browser, { viewport: SIZES[0] });
    const page = await context.newPage();
    await page.setContent(
        `<div style="width:12px;font:16px/18px Arial;overflow-wrap:anywhere">Jefferson</div>
         <div style="width:900px"><p style="max-width:400px;display:flex;
         justify-content:space-between"><span>Total</span><b>112.4</b></p></div>`,
    );
    const seeded = await problems(page);
    check(
        seeded.some((line) => line.includes("Jefferson")) &&
            seeded.some((line) => line.startsWith("held")),
        `the check finds seeded faults (${seeded.join("; ")})`,
    );
    await context.close();

    const faults = [];
    for (const viewport of SIZES) {
        const each = await phone(browser, { viewport });
        const queue = [...screens];
        const work = async () => {
            for (let screen = queue.shift(); screen !== undefined; screen = queue.shift()) {
                const lines = await problemsOf(each, screen).catch((error) => [
                    `did not open: ${error.message.split("\n")[0]}`,
                ]);
                for (const line of lines)
                    faults.push(`${viewport.width} px, ${screen.name}: ${line}`);
            }
        };
        await Promise.all(Array.from({ length: AT_ONCE }, work));
        await each.close();
    }
    for (const fault of faults) console.error(fault);
    check(screens.length > 0, "there is a screen to walk");
    check(faults.length === 0, `nothing is squeezed or held short on ${screens.length} screens`);
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
}
