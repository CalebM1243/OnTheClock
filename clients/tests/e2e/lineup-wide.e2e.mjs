// The Lineup tab with a second column (#2741): your lineup is large and always on the left,
// what to do stands on the right, and neither side runs far past the other.
//
//   npm run build:dashboard && node tests/e2e/lineup-wide.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped after
// two minutes.
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { json, remember } from "./league-answers.mjs";
import { lineupAdvice } from "./league-fixture.mjs";
import { answers, openTab } from "./screens.mjs";

/** How far one column may run past the other. */
const SLACK = 200;
const WIDTHS = [900, 1100, 1440];

const full = lineupAdvice();
const quiet = lineupAdvice(false, false, true);
const [hole] = full.holes;
const [change] = full.changes;
const LINEUPS = {
    "nothing to do": quiet,
    "one spot": { ...full, holes: [hole], changes: [] },
    "four jobs": {
        ...full,
        changes: [change, { ...change, start: { ...change.start, playerId: "another" } }],
    },
};

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const server = await serve(fileURLToPath(new URL("../../dist/dashboard", import.meta.url)), "/app");
const base = `http://127.0.0.1:${server.address().port}/app`;
const browser = await launchBrowser();

/** The boxes of the two columns, once the lineup is drawn. */
const measure = (page) =>
    page.waitForFunction(() => {
        const box = (selector) =>
            [...document.querySelectorAll(selector)]
                .filter((one) => one.checkVisibility() && one.getBoundingClientRect().height > 0)
                .map((one) => one.getBoundingClientRect().toJSON());
        const lineup = box(".otl-lineup-right > .otl-best")[0];
        const others = box(
            ".otl-lineup[data-wide] > :is(.otl-lineup-left, .otl-lineup-low, .otl-lineup-ahead, .otl-notes, .otl-lineup-about)",
        );
        if (!lineup || others.length === 0) return null;
        const under = others.filter((one) => one.x < lineup.x + lineup.width);
        return {
            lineup,
            under,
            side: others.filter((one) => one.x >= lineup.x + lineup.width),
            wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        };
    });

try {
    for (const width of WIDTHS) {
        for (const [name, lineup] of Object.entries(LINEUPS)) {
            const page = await browser.newPage({
                viewport: { width, height: 900 },
                reducedMotion: "reduce",
            });
            page.setDefaultTimeout(WAIT);
            await answers(page);
            await page.route("**/sleeper/leagues/*/lineup?**", (route) => json(route, lineup));
            await page.goto(`${base}/league/`);
            await remember(page);
            await openTab(page, "Lineup");
            await page.waitForTimeout(500);
            const found = await (await measure(page)).jsonValue();
            const left = found.lineup;
            const end = (boxes) => Math.max(...boxes.map((one) => one.y + one.height));
            const apart = Math.round(Math.abs(end(found.side) - end([left, ...found.under])));
            const here = `${width} px, ${name}`;
            const laptop = found.side.some((one) => one.x >= left.x + left.width);
            check(laptop, `${here}: your lineup is on the left`);
            // At 900 px the narrow right column runs longer; the issue's measure is at these two.
            if (width >= 1100)
                check(
                    apart <= SLACK,
                    `${here}: the columns end ${apart} px apart, at most ${SLACK}`,
                );
            check(found.wide <= 0, `${here}: nothing slides sideways`);
            await page.close();
        }
    }
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
