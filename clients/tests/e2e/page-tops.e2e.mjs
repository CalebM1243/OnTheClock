/**
 * One top for the pages beside League (#2265), at the smallest phone: one title, a way back
 * beside it, content on the first screen, and the week's controls on two lines at most.
 */
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { check, serve, WAIT } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { answers } from "./screens.mjs";

const root = join(fileURLToPath(import.meta.url), "../../..");
const SMALLEST = { viewport: { width: 320, height: 844 }, hasTouch: true, isMobile: true };
const PAGES = [
    "streamers",
    "leaders",
    "standings",
    "corrections",
    "roles",
    "touchdowns",
    "outlook",
    "scoring",
    "hindsight",
    "schedule",
    "teams",
];

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
try {
    const context = await browser.newContext(SMALLEST);
    await context.addInitScript(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "e2e-token-0123456789", draftId: null, slots: {} }),
        ),
    );
    const page = await context.newPage();
    await answers(page);
    for (const name of PAGES) {
        await page.goto(`${base}/${name}/`);
        await page.locator(".ots-back a").first().waitFor({ timeout: WAIT });
        const titles = await page.locator("h1:visible").count();
        check(titles === 1, `${name}: one title beside the way back (${titles})`);
    }
    await page.goto(`${base}/leaders/#week-15`);
    await page.locator(".onl-weeks .onl-step").first().waitFor({ timeout: WAIT });
    // Two rows of 44 px buttons and the gap between them.
    const tall = await page.locator(".onl-weeks").evaluate((row) => row.clientHeight);
    check(tall <= 104, `the week's controls are on two lines at most at 320 px (${tall} px)`);
    // The league is one chip, and it opens the settings.
    for (const name of ["leaders", "schedule", "teams", "scoring"]) {
        await page.goto(`${base}/${name}/`);
        const chip = page.locator(".ots-leaguechip .ots-chip");
        await chip.click({ timeout: WAIT });
        await page.locator(".ots-league-form").waitFor({ timeout: WAIT });
        check((await chip.getAttribute("aria-expanded")) === "true", `${name}: the chip opens`);
    }
} finally {
    await browser.close();
    server.close();
}
