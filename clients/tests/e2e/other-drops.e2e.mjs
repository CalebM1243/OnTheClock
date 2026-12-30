// "Other drops" where several players cost the same (issue #3097): one head with the number,
// and each row told apart, on a phone and a laptop.
//
//   npm run build:dashboard && node tests/e2e/other-drops.e2e.mjs
//
// A made-up league; nothing reaches the internet. OTC_SHOTS=<folder> keeps pictures.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { waiverAdvice } from "./league-fixture.mjs";

const LAPTOP = { viewport: { width: 1440, height: 900 } };

function drops() {
    const { roster, moves, week } = waiverAdvice();
    const like = roster[0];
    const row = (name, gain, perGame, over = {}) => ({
        player: { ...like, playerId: name, name, perGame, injury: null },
        gain,
        reason: null,
        pages: false,
        ...over,
    });
    const out = row("Rudy Lark", 6.5, 9.5);
    return {
        add: moves[0].add,
        week,
        weeks: 3,
        reasons: [],
        projectionsAt: null,
        choices: [
            row("Lorne Fairbanks", 6.5, 6.1, { pages: true }),
            row("Abel Stroud", 6.5, 11.2),
            { ...out, player: { ...out.player, injury: "Out" } },
            row("Cass Varga", 6.5, 3.4),
            row("Milo Penn", 6.5, 7.8),
            row("Odell Crane", 2.1, 13.0),
            row("Jude Marsh", null, 15.5, { reason: "His game has started." }),
        ],
    };
}

const root = fileURLToPath(new URL("../..", import.meta.url));
const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch(executablePath ? { executablePath } : {});
try {
    for (const [label, device] of [
        ["390 px", PHONE],
        ["1440 px", LAPTOP],
    ]) {
        for (const colorScheme of ["dark", "light"]) {
            const context = await browser.newContext({ ...device, colorScheme });
            const page = await context.newPage();
            await answerAll(page, false);
            await page.route(/\/drops($|\?)/, (route) => json(route, drops()));
            await page.goto(`${base}/app/league/`);
            await remember(page);
            const bar = page.getByRole("group", { name: "Section" });
            await bar.getByRole("button", { name: "Waivers", exact: true }).click();
            const open = page.getByRole("button", { name: /^Other drops for / }).first();
            await open.click({ timeout: WAIT });
            const box = page.locator(".otl-drops-box").first();
            await box.locator(".otl-drop-head").waitFor({ timeout: WAIT });
            const grouped = box.locator(".otl-drop-group .otl-drop");
            const said = await grouped.locator(".otl-team-sub").allTextContents();
            check(
                (await grouped.count()) === 5 && new Set(said).size === 5,
                `${label} ${colorScheme}: equal drops stand under one number, told apart`,
            );
            check(
                (await box.locator(".otl-drop").count()) === 7,
                `${label} ${colorScheme}: the rest follow, seven rows in all`,
            );
            const wide = await page.evaluate(
                () => globalThis.document.documentElement.scrollWidth > globalThis.innerWidth,
            );
            check(!wide, `${label} ${colorScheme}: no sideways scroll`);
            if (process.env.OTC_SHOTS !== undefined) {
                const file = `other-drops-${label.split(" ")[0]}-${colorScheme}.png`;
                await box.evaluate((el) => el.scrollIntoView({ block: "start" }));
                await page.screenshot({ path: join(process.env.OTC_SHOTS, file) });
            }
            await context.close();
        }
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
