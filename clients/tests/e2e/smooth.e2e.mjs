// A tap on a League tab is answered at once on a phone four times slower than this computer:
// the tab is marked in one paint and the page, which takes longer to draw, follows in a later
// one (ui/after-paint.ts, league/TabBar.tsx).
//
//   npm run build:dashboard && node tests/e2e/smooth.e2e.mjs
//
// Nothing here reaches the internet: the build is served from 127.0.0.1 and every call is
// answered here. The time asked for is about three times what it takes, and only the best of
// three rounds counts, so a busy machine doesn't fail it.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { PHONES, phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SLOWER = 4;
const ROUNDS = 3;
const LIMIT_MS = 160;
const TABS = ["Lineup", "Waivers", "This week"];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 100 seconds, giving up");
    process.exit(2);
}, 100_000);

const button = (page, tab) =>
    page.getByRole("group", { name: "Section" }).getByRole("button", { name: tab, exact: true });

/** Taps `tab`; how long until the next paint, and what the frames showed as marked and open. */
async function tap(page, tab) {
    await page.evaluate(() => {
        globalThis.taps.length = 0;
        globalThis.seen = [];
        const look = () => {
            const marked = document.querySelector('.otl-tabs [aria-pressed="true"]')?.textContent;
            const open = document.querySelector("h1")?.textContent;
            const now = `${marked} over ${open}`;
            if (globalThis.seen.at(-1) !== now) globalThis.seen.push(now);
            globalThis.frame = globalThis.requestAnimationFrame(look);
        };
        look();
    });
    await button(page, tab).tap();
    await page.waitForTimeout(1200);
    return page.evaluate(() => {
        globalThis.cancelAnimationFrame(globalThis.frame);
        return { ms: Math.max(0, ...globalThis.taps), seen: globalThis.seen };
    });
}

const site = await serve(join(root, "dist/dashboard"));
const browser = await launchBrowser();
try {
    const context = await phone(browser, PHONES["390 px"]);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.addInitScript(() => {
        globalThis.taps = [];
        new globalThis.PerformanceObserver((list) => {
            for (const entry of list.getEntries())
                if (entry.interactionId) globalThis.taps.push(entry.duration);
        }).observe({ type: "event", durationThreshold: 16 });
    });
    await page.goto(`http://127.0.0.1:${site.address().port}/league/`);
    // Each page once first, so that its own code is here.
    for (const tab of TABS) {
        await button(page, tab).tap();
        await settled(page);
    }
    const cdp = await context.newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: SLOWER });
    const best = Object.fromEntries(TABS.map((tab) => [tab, Infinity]));
    for (let round = 0; round < ROUNDS; round += 1) {
        for (const tab of TABS) {
            const { ms, seen } = await tap(page, tab);
            best[tab] = Math.min(best[tab], ms);
            if (round === 0)
                check(
                    seen.length === 3 && seen[1].startsWith(`${tab} over `),
                    `${tab} is marked first, then its page opens (${seen.join(", then ")})`,
                );
        }
    }
    for (const [tab, ms] of Object.entries(best))
        check(ms <= LIMIT_MS, `a tap on ${tab} shows within ${LIMIT_MS} ms (${ms} ms)`);
    console.log("e2e: passed");
} finally {
    await browser.close();
    site.close();
    clearTimeout(watchdog);
}
