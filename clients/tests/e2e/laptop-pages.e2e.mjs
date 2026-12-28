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

    await openTab(page, "Season recap");
    const [copy, share] = await Promise.all(
        ["Copy as text", "Share my season"].map((name) =>
            page.getByRole("button", { name }).boundingBox(),
        ),
    );
    const off = Math.abs(copy.y + copy.height / 2 - (share.y + share.height / 2));
    check(off <= 1, `the two buttons of the recap are level (${off} px off)`);

    await page.goto(`${base}/board/`);
    await page.locator(".otb-row").first().waitFor();
    const [chart, order] = await Promise.all(
        [".otb-strip", ".otb-order"].map((part) => page.locator(part).boundingBox()),
    );
    check(chart.height <= 100, `board: the tier chart stays low (${chart.height} px)`);
    check(order.y < chart.y + chart.height, "board: the order choice stands beside the chart");

    await page.goto(`${base}/seasons/`);
    const [what, scoring] = await Promise.all(
        [page.getByRole("group", { name: "What to list" }), page.locator(".otse-scoring")].map(
            (part) => part.boundingBox(),
        ),
    );
    check(scoring.y < what.y + what.height, "best seasons: the choices share a row");

    await page.goto(`${base}/draft-order/`);
    const [teams, how] = await Promise.all(
        ["#oto-teams", "#oto-how"].map((id) => page.locator(id).boundingBox()),
    );
    check(how.x > teams.x + teams.width, "draft order: how to draw stands beside the teams");

    await page.goto(`${base}/cheatsheet/`);
    const see = page.locator(".ot-see");
    await see.waitFor();
    const [row, label, first, mark] = await Promise.all(
        [see, see.locator("span"), see.locator("a").first(), page.locator(".ot-sitefoot-mark")].map(
            (part) => part.boundingBox(),
        ),
    );
    check(mark.y >= row.y + row.height, "See also has a row of its own above the footer's links");
    check(first.x - (label.x + label.width) >= 6, "a gap stands after 'See also'");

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
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
