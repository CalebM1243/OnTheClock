// (Keepers only: Strategies needs a made-up results file.) A closed fold that is a card is one tap row, 44 to 56 px high, and opening it moves
// neither the text sideways nor the gap above it.
//
//   npm run build:dashboard && node tests/e2e/closed-folds.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const path of ["keepers"]) {
        const context = await browser.newContext(PHONE);
        const page = await context.newPage();
        await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
        await page.goto(`${base}/${path}/`, { waitUntil: "load" });
        const folds = page.locator("details.ots-card:not([open])");
        await folds.first().waitFor({ timeout: WAIT });
        const count = await folds.count();
        const handles = await folds.elementHandles();
        check(count > 0, `${path}: there is a closed fold card`);
        for (let i = 0; i < count; i++) {
            const fold = page
                .locator("details.ots-card")
                .nth(
                    await handles[i].evaluate((e) =>
                        [...document.querySelectorAll("details.ots-card")].indexOf(e),
                    ),
                );
            const name = (await fold.locator("summary").innerText()).slice(0, 30);
            const closed = await fold.boundingBox();
            check(
                closed !== null && closed.height >= 44 && closed.height <= 56,
                `${path}: closed "${name}" is ${Math.round(closed?.height ?? 0)} px (44 to 56)`,
            );
            const textBefore = await fold
                .locator("summary")
                .evaluate((e) => e.getBoundingClientRect().left);
            await fold.locator("summary").click();
            const open = await fold.boundingBox();
            const textAfter = await fold
                .locator("summary")
                .evaluate((e) => e.getBoundingClientRect().left);
            check(
                open !== null && (await fold.evaluate((e) => e.open)),
                `${path}: "${name}" opens`,
            );
            check(
                Math.abs(textBefore - textAfter) < 1,
                `${path}: "${name}" does not jump sideways`,
            );
            await fold.locator("summary").click();
        }
        const wide = await page.evaluate(
            () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
        );
        check(!wide, `${path}: no sideways scroll on a phone`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
