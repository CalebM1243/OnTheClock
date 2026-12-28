// The matchup card on a laptop: its quieter lines stand under the scores, beside "See both
// lineups", not across rows of their own below it.
//
//   npm run build:dashboard && node tests/e2e/laptop-matchup.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped after
// two minutes.
import { fileURLToPath } from "node:url";

import { DESKTOP, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { remember } from "./league-answers.mjs";
import { answers, openTab } from "./screens.mjs";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const server = await serve(fileURLToPath(new URL("../../dist/dashboard", import.meta.url)), "/app");
const base = `http://127.0.0.1:${server.address().port}/app`;
const browser = await launchBrowser();

try {
    const page = await browser.newPage({ ...DESKTOP, reducedMotion: "reduce" });
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.goto(`${base}/league/`);
    await remember(page);
    for (const tab of ["This week", "Lineup"]) {
        await openTab(page, tab);
        const card = page.locator("section.otl-match").filter({ visible: true });
        // Each waits to be seen: a card just opened can be asked before its lines are drawn.
        const [sides, note, link] = await Promise.all(
            [".otl-msides", "p.otl-note:not(.otl-left)", ".otl-seeboth"].map((part) =>
                card.locator(part).filter({ visible: true }).first().boundingBox(),
            ),
        );
        check(note.x + note.width <= link.x, `${tab}: the line stands beside the link`);
        check(note.y >= sides.y + sides.height - 1, `${tab}: and under the scores`);
        check(note.y < link.y + link.height, `${tab}: in the link's row, not below it`);
    }
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
