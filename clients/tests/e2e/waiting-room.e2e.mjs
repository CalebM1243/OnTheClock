// Pages that wait for an answer keep its room, so the foot of the page does not show under
// the waiting line and then jump away when the answer arrives. The answer is held back and
// the footer must be below the first screen until then.
//
//   npm run build:dashboard && node tests/e2e/waiting-room.e2e.mjs
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";

import { PHONE, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const browser = await launchBrowser();
const files = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${files.address().port}/`;
try {
    for (const [name, path, held, line] of [
        ["game weather", "outlook/", "**/api/v1/nfl/outlook", "Reading this week's games…"],
        ["team names", "team-names/", "**/trade-league**", "Reading your team…"],
    ]) {
        const context = await contextWithStore(browser, PHONE);
        await context.addInitScript(() => {
            const kept = {
                "ontheclock.dashboard.v1": { token: "k".repeat(24), draftId: null, slots: {} },
                "ontheclock.league.v1": { leagueId: "123456789", username: "someone", name: "L" },
            };
            for (const [key, value] of Object.entries(kept))
                globalThis.localStorage.setItem(key, JSON.stringify(value));
        });
        const page = await context.newPage();
        await page.route(held, () => {}); // never answered
        await page.goto(`${base}${path}`);
        await page.getByText(line).waitFor();
        const top = await page
            .locator(".ot-sitefoot")
            .evaluate((e) => e.getBoundingClientRect().top);
        const screen = PHONE.viewport.height;
        check(top >= screen, `${name}: the foot waits below the screen (${top} of ${screen})`);
        await context.close();
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    files.close();
    files.closeAllConnections();
}
