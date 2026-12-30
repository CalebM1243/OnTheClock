// A card or row that is one button opens wherever it is pressed (#3215), with a mouse and
// with a finger, on the League page. Your leagues and the draft's opponents are pressed the
// same way in all-leagues.e2e.mjs and sideways-draft.e2e.mjs. Motion is left on: the fault
// came from the pressed button's shrinking.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/covered-cards.e2e.mjs
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, drawn, serve } from "./audit.mjs";
import { pressCorners } from "./corner-press.mjs";
import { SCREENS, openScreen } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The screen, and the covered button it must show. */
const LOOK = [
    ["League, This week", ".ot-cover"],
    ["League, Weeks ahead", ".otl-wk-press"],
    ["League, Power rankings", ".otl-power-open"],
];

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch(executablePath ? { executablePath } : {});
const demo = await serve(join(root, "dist/demo"));
const dashboard = await serve(join(root, "dist/dashboard"), "/app");
const bases = {
    demo: `http://127.0.0.1:${demo.address().port}`,
    dashboard: `http://127.0.0.1:${dashboard.address().port}`,
};
try {
    for (const [name, selector] of LOOK)
        for (const [device, settings, touch] of [
            ["laptop", DESKTOP, false],
            ["phone", PHONE, true],
        ]) {
            const context = await browser.newContext(settings);
            const page = await context.newPage();
            page.setDefaultTimeout(WAIT);
            const screen = SCREENS.find((s) => s.name === name);
            await openScreen(page, bases, screen);
            await page.locator(`${selector}:visible`).first().waitFor();
            // What is still arriving would move the card from under the point.
            await drawn(page);
            await page.waitForTimeout(500);
            const { pressed, missed } = await pressCorners(page, { touch, selector });
            check(
                pressed > 0 && missed.length === 0,
                `${name}, ${device}: ${pressed} pressed in the card's corner, missed: ${missed}`,
            );
            await context.close();
        }
} finally {
    await browser.close();
    demo.close();
    dashboard.close();
}
clearTimeout(watchdog);
console.log("e2e: passed");
