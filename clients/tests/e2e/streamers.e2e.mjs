// Defenses and kickers ahead (issue #2204): 32 clubs by four weeks at 320, 390 and
// 1366 px, dark and light, the club's column staying as the weeks scroll. The league is
// made up; nothing leaves this computer.
// Run after `npm run build:dashboard`: `node tests/e2e/streamers.e2e.mjs`.
// OTC_SHOTS=<folder> saves pictures.
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { axeProblems, layoutProblems, targetProblems } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const shots = process.env.OTC_SHOTS;
let failed = false;
const check = (ok, what, found = "") => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}${ok ? "" : ` ${JSON.stringify(found)}`}`);
    failed ||= !ok;
};

const CLUBS = (
    "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE " +
    "NO NYG NYJ PHI PIT SEA SF TB TEN WAS"
).split(" ");
const HOLDERS = ["taken", "yours", "free", "taken", "free"];
const rows = CLUBS.map((team, at) => ({
    team,
    // As long as the real ones get: width is what hid the last week on a small phone.
    name: at % 2 ? "Jacksonville Jaguars" : at % 4 ? "Christopher Vanderlinden" : `${team} defense`,
    opponentTotal: 17 + (at % 9),
    started: false,
    holder: HOLDERS[at % HOLDERS.length],
    holderName: at % 3 === 0 ? "The Longest Team Name Anyone Ever Typed" : "Gravy Boat",
    cells: [11, 12, 13, 14].map((week, n) => ({
        week,
        bye: at % 11 === 4 && n === 1,
        home: (at + n) % 2 === 0,
        opponent: at % 11 === 4 && n === 1 ? null : CLUBS[(at + n + 1) % CLUBS.length],
        points: at % 11 === 4 && n === 1 ? null : Math.round((11 - at * 0.25 + (n % 2)) * 10) / 10,
    })),
}));
const answer = {
    week: 11,
    weeks: [11, 12, 13, 14],
    rows,
    scoring: "league",
    spots: ["DEF", "K"],
    projectionsRead: true,
    linesAt: null,
};

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/streamers/index.html`;
const browser = await launchBrowser();
try {
    for (const [width, height, scheme] of [
        [320, 640, "dark"],
        [390, 844, "dark"],
        [390, 844, "light"],
        [1366, 800, "dark"],
        [1366, 800, "light"],
    ]) {
        const touch = width < 700;
        const context = await browser.newContext({
            viewport: { width, height },
            colorScheme: scheme,
            bypassCSP: true, // the accessibility checker is put into the page
            hasTouch: touch,
            isMobile: touch,
            deviceScaleFactor: shots ? 2 : 1,
        });
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        await page.route("**/api/**", (route) => {
            const path = new globalThis.URL(route.request().url()).pathname;
            if (path.endsWith("/streamers")) return route.fulfill({ json: answer });
            return route.fulfill({ status: 404, json: {} });
        });
        await page.goto(url);
        await page.locator(".ost-grid tbody tr").first().waitFor({ timeout: 15_000 });
        const at = `${width}px ${scheme}`;
        const count = await page.locator(".ost-grid tbody tr").count();
        check(count === 32, `${at}: 32 clubs`, count);
        const wide = await layoutProblems(page, "#app", width);
        check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
        const small = await targetProblems(page, ".ots-page", touch);
        check(small.length === 0, `${at}: taps are big enough`, small);
        const problems = await axeProblems(page);
        check(problems.length === 0, `${at}: nothing for a screen reader to trip on`, problems);
        if (shots) await page.screenshot({ path: join(shots, `${width}-${scheme}.png`) });
        const hidden = await page.evaluate(() => {
            const scroll = globalThis.document.querySelector(".ost-scroll");
            return scroll.scrollWidth - scroll.clientWidth;
        });
        check(hidden <= 0, `${at}: all four weeks are on screen`, hidden);
        const stays = await page.evaluate(() => {
            const scroll = globalThis.document.querySelector(".ost-scroll");
            const name = scroll.querySelector("tbody th");
            const before = name.getBoundingClientRect().left;
            scroll.scrollLeft = scroll.scrollWidth;
            return Math.abs(name.getBoundingClientRect().left - before);
        });
        check(stays <= 1, `${at}: the club's column stays`, stays);
        await page.getByRole("button", { name: "Week 12" }).click();
        check(errors.length === 0, `${at}: no errors`, errors);
        await context.close();
    }
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
