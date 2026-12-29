// The draft prep pages in midseason (#1708): the line under "Your league", and its two links
// open that tab of the chosen league on the League page, in Chromium with the clock held on a
// Sunday in October.
//
//   npm run build:dashboard && node tests/e2e/drafts-only.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { keeperLeague } from "./league-fixture.mjs";
import { LEAGUE, answerAll, remember } from "./league-answers.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const [name, device] of [
        ["phone", PHONE],
        ["desktop", DESKTOP],
    ]) {
        for (const [link, tab] of [
            ["Lineup", "lineup"],
            ["Waivers", "waivers"],
        ]) {
            const context = await browser.newContext(device);
            const page = await context.newPage();
            await page.clock.setFixedTime(new Date("2026-10-04T18:00:00Z"));
            await answerAll(page, false);
            // The league has drafted: a league still to draft gets no line.
            const read = keeperLeague();
            await page.route("**/api/v1/keepers/sleeper/**", (route) =>
                route.fulfill({ json: { ...read, league: { ...read.league, drafted: true } } }),
            );
            // The built folder has no /app in it; the server that serves it does.
            // The page may still be fetching a file ahead when the check is over and closes
            // it: only then is an answer that can't be given no fault.
            let over = false;
            await page.route(`${base}/app/**`, async (route) => {
                const url = route.request().url().replace("/app/", "/");
                try {
                    await route.fulfill({ response: await route.fetch({ url }) });
                } catch (error) {
                    if (!over) throw error;
                }
            });
            await page.goto(`${base}/scouting/`);
            await remember(page);
            const line = page.locator(".ots-drafts-only");
            await line.waitFor({ timeout: WAIT });
            await line.getByRole("link", { name: link }).click();
            const chosen = page.locator('.otl-tabs button[aria-pressed="true"]');
            await page.waitForURL(`**/app/league/**`, { timeout: WAIT });
            await chosen.filter({ hasText: link }).waitFor({ timeout: WAIT });
            const league = await page.evaluate(() =>
                globalThis.localStorage.getItem("ontheclock.league.v1"),
            );
            check(league.includes(LEAGUE), `${name}: ${link} opens the ${tab} tab of the league`);
            over = true;
            await context.close();
        }
    }
} finally {
    await browser.close();
    server.close();
}
console.log("e2e: drafts-only ok");
