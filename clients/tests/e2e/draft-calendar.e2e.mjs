// "Add to calendar" (issue #2339) in Chromium, on the Draft page before the draft, at 390 and
// 320 px: the page passes the layout checks with the button on it, and a tap starts the
// download of the calendar file. The league is made up.
//
//   npm run build:dashboard && node tests/e2e/draft-calendar.e2e.mjs
//
// Nothing here reaches the internet: every request the page makes is answered here.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { keeperLeague } from "./league-fixture.mjs";

const NARROW = { ...SMALL_PHONE, viewport: { width: 320, height: 700 } };
const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const STATE = {
    guillotine: false,
    name: "Office",
    status: "pre_draft",
    draftId: "9001",
    hasPlayers: false,
};

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"), "/app");
const url = `http://127.0.0.1:${server.address().port}/app/`;
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", NARROW],
    ]) {
        const context = await browser.newContext({ ...device, acceptDownloads: true });
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        const league = keeperLeague();
        Object.assign(league.league, { draftDate: Date.now() + 9 * 86_400_000, drafted: false });
        await answerAll(page, false, false, false, STATE);
        await page.route("**/api/v1/keepers/sleeper/**", (route) => json(route, league));
        await page.route("**/auth/me", (route) =>
            json(route, { signedIn: true, google: true, email: "dana@example.com" }),
        );
        await page.goto(url);
        await remember(page);
        const button = page.getByRole("button", { name: "Add to calendar" });
        await button.waitFor();
        const found = await pageProblems(page, null, device);
        for (const line of found) console.log(`${name}: ${line}`);
        check(found.length === 0, `${name}: the page passes the layout checks`);
        const [download] = await Promise.all([page.waitForEvent("download"), button.click()]);
        check(download.suggestedFilename() === "draft.ics", `${name}: the download starts`);
        const file = readFileSync(await download.path(), "utf8");
        check(file.startsWith("BEGIN:VCALENDAR\r\n"), `${name}: it is a calendar file`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
