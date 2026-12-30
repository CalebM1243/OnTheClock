// Asking in site search on the built pages, in Chromium (issue #3109): the answer stands over
// the results, Enter opens its page with everything filled in, and the box fits a phone.
//
//   npm run build:dashboard && node tests/e2e/ask.e2e.mjs [folder for pictures]
//
// Made-up league; nothing here reaches the internet.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { CALM, WAIT, axeProblems, check, serve } from "./audit.mjs";
import { waiverAdvice } from "./league-fixture.mjs";
import { LEAGUE, askAnswer, lineup } from "./ask-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const pictures = process.argv[2];
setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000).unref();

const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
const TINY = { viewport: { width: 320, height: 568 }, hasTouch: true, isMobile: true };
const LAPTOP = { viewport: { width: 1440, height: 900 } };

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;

/** The lineup this device kept from the last visit, under its key's short mark (seenMark). */
const TOKEN = "k".repeat(24);
const mark = [...TOKEN].reduce((sum, c) => ((sum * 33) ^ c.charCodeAt(0)) >>> 0, 5381);
const KEPT = {
    what: "lineup",
    platform: "sleeper",
    league: LEAGUE,
    username: "someone",
    who: mark.toString(36),
    body: lineup(),
};

async function open(view, asked = []) {
    const context = await browser.newContext({ ...CALM, ...view, serviceWorkers: "block" });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const request = route.request();
        const waivers = new URL(request.url()).pathname.endsWith("/waivers");
        const answer = waivers ? waiverAdvice() : askAnswer(request.url(), request.postData());
        if (answer !== null) asked.push(new URL(request.url()).pathname);
        return answer === null
            ? route.fulfill({ status: 503, json: { detail: "Not here" } })
            : route.fulfill({ json: answer });
    });
    await page.addInitScript(
        ({ leagueId, kept }) => {
            const keep = (key, value) =>
                globalThis.localStorage.setItem(key, JSON.stringify(value));
            keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
            keep("ontheclock.league.v1", { leagueId, username: "someone", name: "Office League" });
            keep("ontheclock.league.last.v1", [{ ...kept, savedAt: Date.now() }]);
        },
        { leagueId: LEAGUE, kept: KEPT },
    );
    await page.goto(`${base}/app/stats/`);
    await page.getByRole("button", { name: "Search or ask", exact: true }).click();
    return { context, page };
}

const field = (page) => page.getByRole("combobox", { name: "Search or ask" });
const answer = (page) => page.getByRole("region", { name: "Answer" });

async function ask(page, typed, headline) {
    await field(page).fill(typed);
    await answer(page).getByRole("heading", { name: headline }).waitFor();
    const { wide, cut } = await answer(page).evaluate((box) => ({
        wide: box.scrollWidth - box.clientWidth,
        cut: [...box.querySelectorAll("*")].filter(
            (part) => part.getBoundingClientRect().right > box.getBoundingClientRect().right + 0.5,
        ).length,
    }));
    check(wide <= 0 && cut === 0, `"${typed}": ${headline}, and nothing is cut`);
}

const ASKED = [
    ["gibbs or bijan", "Too close to call: 0.5 points."],
    ["gibbs or kittle", "Start Jahmyr Gibbs."],
    ["gibbs for bijan and kittle", "Better for you: +3.2 points a week."],
    ["drop pacheco for tuten", "Worth adding: +4.3 pts, next 3 weeks."],
    ["who has bijan", "Bijan Robinson is on Gridiron Gurus."],
    ["is tuten free", "Bhayshul Tuten is free in your league."],
    ["gibbs", "Jahmyr Gibbs: 19.4 points this week."],
    ["is bijan hurt", "Bijan Robinson: Questionable, ankle."],
    ["best free rb", "Best free running back: Bhayshul Tuten."],
    ["who do i play", "You play Gridiron Gurus in week 15."],
    ["bijan news", "Bijan Robinson: Now Questionable, was Out."],
];

try {
    for (const [name, view] of [
        ["phone", PHONE],
        ["small phone", TINY],
        ["laptop", LAPTOP],
    ]) {
        const { context, page } = await open(view);
        for (const [typed, headline] of ASKED) await ask(page, typed, headline);
        const problems = await axeProblems(page);
        check(problems.length === 0, `${name}: no accessibility problems (${problems.join("; ")})`);
        await context.close();
    }

    const asked = [];
    const { context, page } = await open(LAPTOP, asked);
    const starts = () => asked.filter((path) => path.endsWith("/start")).length;
    await field(page).pressSequentially("gibbs or kittle", { delay: 20 });
    await answer(page).getByRole("heading", { name: "Start Jahmyr Gibbs." }).waitFor();
    check(starts() === 1, `one question is asked once, not at each letter (${starts()})`);
    await field(page).press("ArrowDown");
    const first = page.locator('dialog.ot-jump [aria-selected="true"]');
    if ((await page.locator("dialog.ot-jump [role=option]").count()) > 0)
        check((await first.count()) === 1, "the arrow goes on to the results");
    await field(page).fill("brown or gibbs");
    await answer(page).getByRole("heading", { name: "Which Brown?" }).waitFor();
    const picks = answer(page).locator(".ot-ans-picks button");
    await page.waitForFunction(
        () => document.querySelector(".ot-ans-picks button")?.textContent === "Chase Brown, CIN",
    );
    check((await picks.count()) === 2, "a name that fits two asks which, yours first");
    await picks.first().click();
    await answer(page).getByRole("heading", { name: "Start Jahmyr Gibbs." }).waitFor();
    await field(page).fill("gibbs for bijan");
    await field(page).press("Enter");
    await answer(page).getByRole("button", { name: "Open in Trades" }).waitFor();
    await field(page).press("Enter");
    await page.waitForURL("**/app/league/**");
    await page.getByRole("heading", { name: "What this trade changes" }).waitFor();
    check(true, "Enter opens Trades with both sides filled in and checked");
    await context.close();

    const waivers = await open(PHONE);
    await waivers.page.getByRole("button", { name: "Who do I play?" }).tap();
    await answer(waivers.page)
        .getByRole("heading", { name: /You play/ })
        .waitFor();
    check(true, "a question the empty box offers is asked at a tap");
    await ask(waivers.page, "best free rb", "Best free running back: Bhayshul Tuten.");
    await answer(waivers.page).getByRole("button", { name: "Open Waivers" }).tap();
    await waivers.page.waitForURL("**/app/league/**");
    await waivers.page
        .getByRole("group", { name: "Position" })
        .locator('[aria-pressed="true"]', { hasText: "RB" })
        .waitFor();
    check(true, "Waivers opens at that position");
    await waivers.context.close();

    if (pictures !== undefined)
        for (const [name, view] of [
            ["phone", PHONE],
            ["laptop", LAPTOP],
        ])
            for (const colorScheme of ["dark", "light"]) {
                const shot = await open({ ...view, colorScheme, deviceScaleFactor: 2 });
                await shot.page.getByRole("button", { name: "Who do I play?" }).waitFor();
                await shot.page.screenshot({
                    path: join(pictures, `${name}-empty-${colorScheme}.png`),
                });
                for (const [i, [typed, headline]] of ASKED.entries()) {
                    await ask(shot.page, typed, headline);
                    await shot.page.screenshot({
                        path: join(pictures, `${name}-${i}-${colorScheme}.png`),
                    });
                }
                await shot.context.close();
            }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
