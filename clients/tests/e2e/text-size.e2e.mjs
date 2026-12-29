// The pages are set in the body size, not in the size meant for labels (issue #1831): on
// This week, Lineup, Waivers and the trade ideas, on a phone and on a laptop, under 42% of
// the characters on screen are 13 px or smaller. Sentences are 15; column heads, a player's
// club line, tags and tabs stay small. The footer, a list of links that grows with the pages, is not counted. The trade checker is left out: it is a
// grid of faces, and a name under a face is a caption.
//
//   npm run build:dashboard && npm run build:demo && node tests/e2e/text-size.e2e.mjs
//
// Nothing reaches the internet: the builds are served from 127.0.0.1 and every request the
// pages make is answered here. Every wait has a limit, and the run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { PHONES, phone, screensOf, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const LIMIT = 42;
const SMALL_PX = 13;
const SIZES = {
    phone: PHONES["390 px"],
    laptop: { viewport: { width: 1366, height: 768 } },
};
const TABS = ["This week", "Lineup", "Waivers"];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** The characters on screen, and how many of them are small. Text only a screen reader gets,
 * and text inside a closed fold, is not on screen. */
export function smallShare(page, smallPx) {
    return page.evaluate((limit) => {
        const walker = document.createTreeWalker(document.body, globalThis.NodeFilter.SHOW_TEXT);
        let all = 0;
        let small = 0;
        for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
            const text = node.textContent.trim();
            const parent = node.parentElement;
            if (text === "" || parent === null || parent.closest("script, style, footer") !== null)
                continue;
            const box = parent.getBoundingClientRect();
            if (box.width <= 1 || box.height <= 1) continue;
            if (!parent.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true }))
                continue;
            all += text.length;
            const size = Number.parseFloat(globalThis.getComputedStyle(parent).fontSize);
            if (size <= limit + 0.01) small += text.length;
        }
        return { all, small };
    }, smallPx);
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const demo = await serve(join(root, "dist/demo"));

try {
    // It counts what it is for: 10 small characters of 30, and nothing hidden.
    const seeded = await browser.newPage();
    await seeded.setContent(
        `<p style="font-size:15px">twenty characters ok</p><p style="font-size:13px">ten chars.</p>
         <p style="font-size:13px;display:none">not on screen</p>
         <details><summary style="font-size:15px"></summary><p style="font-size:13px">closed</p></details>`,
    );
    const seen = await smallShare(seeded, SMALL_PX);
    check(seen.all === 30 && seen.small === 10, `the count is right (${JSON.stringify(seen)})`);
    await seeded.close();

    const screens = [
        ...screensOf(site, demo).filter(({ name }) => TABS.includes(name)),
        {
            name: "Trade ideas",
            url: screensOf(site, demo, "Trades")[0].url,
            act: async (page) => {
                for (const name of ["Trades", "Find a trade"]) {
                    await page.getByRole("button", { name, exact: true }).first().click();
                    await page.mouse.move(0, 0);
                    await settled(page);
                }
            },
        },
    ];
    check(screens.length === TABS.length + 1, `the screens are found (${screens.length})`);
    for (const [device, settings] of Object.entries(SIZES)) {
        const context = await phone(browser, settings);
        for (const screen of screens) {
            const page = await context.newPage();
            page.setDefaultTimeout(WAIT);
            await screen.before?.(page);
            await page.goto(screen.url);
            await settled(page);
            await screen.act?.(page);
            const { all, small } = await smallShare(page, SMALL_PX);
            const share = all === 0 ? 100 : Math.round((100 * small) / all);
            check(
                all > 400 && share < LIMIT,
                `${device}, ${screen.name}: ${share}% of ${all} characters are small, under ${LIMIT}%`,
            );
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
