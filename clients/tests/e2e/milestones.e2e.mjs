// The milestones page with made-up players, at 320, 390 and 1366 px, dark and light: it
// fits, its taps are big enough, the accessibility check passes, and "Show all" shows the
// rest. Run after `npm run build:dashboard`: `node tests/e2e/milestones.e2e.mjs`.
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { axeProblems, layoutProblems, targetProblems } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
let failed = false;
const check = (ok, what, found = "") => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}${ok ? "" : ` ${JSON.stringify(found)}`}`);
    failed ||= !ok;
};

const player = (n, more = {}) => ({
    playerId: `p${n}`,
    name: n === 0 ? "Bartholomew Featherstonehaugh-Montgomery" : `Player Number${n}`,
    position: "WR",
    team: "SEA",
    injury: null,
    ...more,
});
const mark = (n, more = {}) => ({
    player: player(n),
    stat: "rec_yd",
    kind: "season",
    mark: 1000,
    have: 999 - n,
    missing: 1 + n,
    average: 61,
    gamesLeft: 2,
    ...more,
});
const answer = {
    season: 2026,
    week: 16,
    live: false,
    marks: [
        ...Array.from({ length: 25 }, (_, n) =>
            mark(n, n === 1 ? { player: player(1, { injury: "Questionable" }) } : {}),
        ),
        mark(30, { kind: "career", stat: "pass_yd", mark: 40000, have: 39990, missing: 10 }),
        mark(31, { have: 1012, missing: 0 }),
    ],
    birthdays: [{ player: player(40), on: "2026-12-29", age: 26 }],
    former: [{ player: player(41), club: "CHI" }],
};

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/milestones/index.html`;
const browser = await launchBrowser();
try {
    for (const [width, height, scheme] of [
        [320, 640, "dark"],
        [390, 844, "light"],
        [1366, 768, "dark"],
        [1366, 768, "light"],
    ]) {
        const touch = width < 700;
        const context = await browser.newContext({
            viewport: { width, height },
            colorScheme: scheme,
            bypassCSP: true, // the accessibility checker is put into the page
            hasTouch: touch,
            isMobile: touch,
            deviceScaleFactor: process.env.OTC_SHOTS ? 2 : 1,
        });
        await context.route("**/api/v1/milestones", (route) => route.fulfill({ json: answer }));
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        await page.goto(url, { waitUntil: "networkidle" });
        const at = `${width}px ${scheme}`;
        await page.locator(".oms-row").first().waitFor();
        const wide = await layoutProblems(page, "#app", width);
        check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
        const small = await targetProblems(page, ".ots-page", touch);
        check(small.length === 0, `${at}: taps are big enough`, small);
        const axe = await axeProblems(page, "#app");
        check(axe.length === 0, `${at}: the accessibility check passes`, axe);
        if (process.env.OTC_SHOTS)
            await page.screenshot({
                path: `${process.env.OTC_SHOTS}/${width}-${scheme}.png`,
                fullPage: true,
            });
        const rows = () => page.locator("[aria-labelledby=oms-close] .oms-row").count();
        check((await rows()) === 20, `${at}: the first 20`, await rows());
        await page.getByRole("button", { name: "Show all 26" }).click();
        check((await rows()) === 26, `${at}: then all`, await rows());
        check(errors.length === 0, `${at}: no errors in the page`, errors);
        await context.close();
    }
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
