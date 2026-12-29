// Two long league names at the top of the cheat sheet on a small phone (#3006): each stays in
// its own box, also a name of thirty letters with no spaces.
//
//   npm run build:dashboard && node tests/e2e/sheet-names.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { answerAll } from "./league-answers.mjs";

const NAMES = ["Sunday Crew on ESPN", "Abcdefghijklmnopqrstuvwxyzabcd"];
const root = fileURLToPath(new URL("../..", import.meta.url));
const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const width of [320, 390]) {
        const context = await browser.newContext({ ...PHONE, viewport: { width, height: 800 } });
        const page = await context.newPage();
        await answerAll(page, false);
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
        await page.evaluate((names) => {
            const drafts = names.map((name, i) => ({
                platform: "sleeper",
                leagueId: `100000000000000011${i}`,
                name,
                start: Date.now() + (i + 1) * 86_400_000,
            }));
            globalThis.localStorage.setItem(
                "ontheclock.league.drafts.v1",
                JSON.stringify({ at: Date.now(), drafts }),
            );
        }, NAMES);
        await page.goto(`${base}/cheatsheet/`);
        const boxes = page.locator(".ots-switch button");
        await boxes.first().waitFor({ timeout: WAIT });
        const spills = await boxes.evaluateAll((all) =>
            all.filter((box) => box.scrollWidth > box.clientWidth).map((box) => box.textContent),
        );
        check(spills.length === 0, `${width} px: every name stays in its box (${spills.join()})`);
        check((await boxes.count()) === NAMES.length + 1, `${width} px: both leagues are there`);
        over = true;
        await context.close();
    }
} finally {
    await browser.close();
    server.close();
}
console.log("e2e: sheet-names ok");
