// "Switch league" opens the list over the page, on phones and a laptop: nothing behind it
// moves, it fits the screen, Back and Escape close it and stay on the page, and the button has
// the focus again.
//
//   npm run build:dashboard && node tests/e2e/league-list.e2e.mjs
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { PHONES, phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS;
const watchdog = setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000);
const SCREENS = { ...PHONES, "1366 px": { viewport: { width: 1366, height: 800 } } };

const button = (page) => page.getByRole("button", { name: "Switch league" });
const list = (page) => page.getByRole("dialog", { name: "Your leagues" });
const behind = (page) =>
    page.evaluate(() =>
        [...document.querySelectorAll(".ots-frame :is(h1, h2, .otl-bar, .ots-card)")]
            .filter((one) => one.closest("dialog") === null)
            .map((one) => Math.round(one.getBoundingClientRect().top)),
    );

async function opened(page) {
    await button(page).click();
    await page.getByRole("button", { name: "Add a league" }).waitFor();
    await settled(page);
}

async function closed(page, how, name) {
    await list(page).waitFor({ state: "detached" });
    check(
        await button(page).evaluate((one) => one === document.activeElement),
        `${name}: ${how} closes it and the button has the focus`,
    );
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
try {
    for (const [name, settings] of Object.entries(SCREENS)) {
        const context = await phone(browser, settings);
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await page.goto(`http://127.0.0.1:${site.address().port}/league/`);
        await settled(page);
        await page.getByRole("button", { name: "Lineup", exact: true }).first().click();
        await settled(page);
        const before = await behind(page);
        await opened(page);
        if (SHOTS) await page.screenshot({ path: join(SHOTS, `league-list-${name}.png`) });
        const now = await behind(page);
        check(String(before) === String(now), `${name}: nothing behind the list moves`);
        const at = await list(page).boundingBox();
        const { width, height } = settings.viewport;
        const fits = at.x >= 0 && at.y >= 0 && at.x + at.width <= width;
        check(fits && at.y + at.height <= height + 1, `${name}: the list fits the screen`);
        await page.goBack();
        await closed(page, "Back", name);
        check((await behind(page)).length === before.length, `${name}: Back stays on Lineup`);
        await opened(page);
        await page.keyboard.press("Escape");
        await closed(page, "Escape", name);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
}
