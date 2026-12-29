// How a few pages sit on a laptop, where a screenshot would be the only other way
// to notice.
//
//   npm run build:dashboard && node tests/e2e/laptop-pages.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped after
// two minutes.
import { fileURLToPath } from "node:url";

import { DESKTOP, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { json, remember } from "./league-answers.mjs";
import { playoffOddsOver, transactionsCard } from "./league-fixture.mjs";
import { answers, openTab } from "./screens.mjs";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const server = await serve(fileURLToPath(new URL("../../dist/dashboard", import.meta.url)), "/app");
const base = `http://127.0.0.1:${server.address().port}/app`;
const browser = await launchBrowser();

try {
    const page = await browser.newPage({ ...DESKTOP, reducedMotion: "reduce" });
    page.setDefaultTimeout(WAIT);
    await answers(page);
    await page.route("**/transactions**", (route) =>
        json(route, { ...transactionsCard(false), mine: 1 }),
    );
    await page.route("**/playoff-odds**", (route) => json(route, playoffOddsOver(false)));
    await page.goto(`${base}/league/`);
    await remember(page);

    await openTab(page, "League rules");
    const cards = page.locator(".otl-rules > *");
    await cards.nth(2).waitFor();
    const boxes = await cards.evaluateAll((all) =>
        all.slice(1).map((card) => {
            const { left, top, bottom } = card.getBoundingClientRect();
            return { left, top, bottom };
        }),
    );
    const columns = [...new Set(boxes.map((box) => box.left))];
    check(columns.length === 2, "the rules sit in two columns");
    for (const left of columns) {
        const column = boxes.filter((box) => box.left === left).sort((a, b) => a.top - b.top);
        const hole = Math.max(0, ...column.slice(1).map((box, i) => box.top - column[i].bottom));
        check(hole <= 16, `no hole between the rule cards (${hole} px)`);
    }

    await openTab(page, "Weeks ahead");
    await page.locator(".otl-wk-list summary").first().click();
    const seats = await page.locator(".otl-wk-seats").first().boundingBox();
    check(seats.width <= 640, `a week's players keep their points near (${seats.width} px)`);

    await openTab(page, "What if");
    await page.getByRole("button", { name: "Lineups", exact: true }).click();
    const [table, changed] = await Promise.all(
        [".otw-both", ".otw-weeks"].map((card) => page.locator(card).boundingBox()),
    );
    check(changed.x > table.x + table.width, "what if: the changed weeks stand beside the table");
    await page.getByRole("button", { name: "Schedules", exact: true }).click();
    const teamNames = page.locator(".otw-swaps tbody .otl-team-name");
    await teamNames.first().waitFor();
    const cut = await teamNames.evaluateAll(
        (all) => all.filter((name) => name.scrollWidth > name.clientWidth).length,
    );
    check(cut === 0, `what if: whole team names on a laptop (${cut} cut)`);

    await openTab(page, "Season recap");
    const [copy, share] = await Promise.all(
        ["Copy as text", "Share my season"].map((name) =>
            page.getByRole("button", { name }).boundingBox(),
        ),
    );
    const off = Math.abs(copy.y + copy.height / 2 - (share.y + share.height / 2));
    check(off <= 1, `the two buttons of the recap are level (${off} px off)`);

    await page.goto(`${base}/seasons/`);
    await page.locator(".otse-list li").first().waitFor();
    const controls = await page.locator(".otse-controls").boundingBox();
    check(controls.height <= 180, `best seasons: the choices are short (${controls.height} px)`);

    await page.goto(`${base}/draft-order/`);
    const [teams, how] = await Promise.all(
        ["#oto-teams", "#oto-how"].map((id) => page.locator(id).boundingBox()),
    );
    check(how.x > teams.x + teams.width, "draft order: how to draw stands beside the teams");

    await page.goto(`${base}/standings/`);
    const names = page.locator(".onf-table tbody .ot-club");
    await names.first().waitFor();
    const lefts = await names.evaluateAll((all) =>
        all.slice(0, 4).map((name) => {
            const words = document.createRange();
            words.selectNodeContents(name);
            return Math.round(words.getBoundingClientRect().left);
        }),
    );
    check(new Set(lefts).size === 1, `standings: club names share a left edge (${lefts})`);

    const total = {
        ...{ advised: 1, right: 1, wrong: 0, level: 0, unknown: 0 },
        ...{ made: 0, points: 2, outReplaced: 0, outPoints: 0 },
    };
    const weeks = [{ week: 4, state: "waiting", swaps: [] }];
    await page.route("**/advice-record", (route) =>
        json(route, { season: 2026, missing: [], total, weeks }),
    );
    await page.route("**/pickup-record", (route) =>
        json(route, {
            season: 2026,
            scored: true,
            pickups: [],
            total: { advised: 0, made: 0, madePoints: 0, scored: 0, allPoints: 0, lost: 0 },
        }),
    );
    await page.goto(`${base}/record/`);
    await page.locator(".otrc-pickups").waitFor();
    const [week, pickups] = await Promise.all(
        [".otrc-weeks", ".otrc-pickups"].map((part) => page.locator(part).boundingBox()),
    );
    check(pickups.x > week.x + week.width, "lineup record: pickups stand beside the weeks");
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
