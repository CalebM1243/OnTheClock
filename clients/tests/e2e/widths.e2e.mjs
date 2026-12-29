// The widths between a phone and a computer, and an older phone (#1223): Board names on a
// phone held sideways, the choices of Dynasty's "Add pick", and Strategies on iOS 15,
// which has none of the newer list methods.
//
//   npm run build:dashboard && node tests/e2e/widths.e2e.mjs
//
// Made-up players; nothing reaches the internet. Every wait has a limit, and the whole run
// is stopped after two minutes.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, check, serve } from "./audit.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const players = Array.from({ length: 8 }, (_, i) => ({
    playerId: `p${i}`,
    name: `Christopher Longname ${i}`,
    position: ["QB", "RB", "WR", "TE"][i % 4],
    team: "KC",
    points: 300 - i,
    value: 120 - i * 3,
    valueRank: i + 1,
    overallTier: 1 + Math.floor(i / 4),
    positionTier: 1,
    adp: i + 3,
    adpGap: 1,
    adpChange: 0,
    label: null,
    injury: null,
    place: i + 1,
}));
const LAST_WEEK = {
    won: true,
    points: 111.1,
    opponentPoints: 101.1,
    until: "2100-01-01T00:00:00Z",
};
const ANSWERS = {
    "board?": {
        season: "2027",
        standsInFor: null,
        unread: false,
        source: "madeup",
        teams: 12,
        ppr: 1,
        passTd: 4,
        superflex: false,
        listField: "adp_ppr",
        researchUsed: false,
        adpDays: 7,
        historyDays: 8,
        replacement: {},
        players,
    },
    "board/notes": [],
    account: {
        name: "jake",
        signIn: "google",
        email: "jake@example.com",
        createdAt: "2026-12-01T10:00:00Z",
        lastSeenAt: "2026-12-14T22:00:00Z",
        sessions: [],
        kept: [],
    },
    "dynasty/": {
        format: "1qb",
        season: "2027",
        horizon: 3,
        teams: 12,
        fittedOn: "made up",
        players,
        picks: [1, 2, 3, 4].flatMap((round) =>
            [null, 1, 12].map((slot) => ({ round, slot, value: Math.round(100 / round) })),
        ),
        margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
        evenLead: 0.1,
    },
};

async function answer(route) {
    const url = route.request().url();
    if (url.includes("/api/v1/strategies"))
        return route.fulfill({
            contentType: "application/json",
            body: readFileSync(
                join(root, "../backend/src/ontheclock/showcase/strategies.json"),
                "utf8",
            ),
        });
    const key = Object.keys(ANSWERS)
        .sort((a, b) => b.length - a.length)
        .find((part) => url.includes(`/api/v1/${part}`));
    if (key === undefined) return route.fulfill({ status: 404, body: "{}" });
    return route.fulfill({
        contentType: "application/json",
        body: JSON.stringify(ANSWERS[key]),
    });
}

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch(executablePath ? { executablePath } : {});
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}/`;

async function open(path, width, prepare) {
    const context = await browser.newContext({ viewport: { width, height: 800 } });
    context.setDefaultTimeout(WAIT);
    if (prepare) await context.addInitScript(prepare);
    const page = await context.newPage();
    await page.route("**/api/v1/**", answer);
    await page.goto(`${base}${path}`);
    return page;
}

try {
    for (const width of [390, 521, 568, 600, 700, 760, 768, 820, 1024, 1280]) {
        const board = await open("board/", width);
        await board.locator(".otb-tier .otb-main").first().waitFor();
        const names = await board
            .locator(".otb-tier .otb-main")
            .evaluateAll((all) => Math.min(...all.map((e) => e.getBoundingClientRect().width)));
        check(names >= 120, `board at ${width}: names have ${Math.round(names)} px`);
        // From an upright tablet on, two columns, and nothing to scroll sideways.
        const seen = await board.evaluate(() => {
            const rows = document.querySelector(".otb-rows");
            const { clientWidth, scrollWidth } = document.documentElement;
            const columns = globalThis.getComputedStyle(rows).gridTemplateColumns.split(" ").length;
            return { columns, over: scrollWidth - clientWidth };
        });
        const columns = width >= 760 ? 2 : 1;
        check(
            seen.columns === columns && seen.over === 0,
            `board at ${width}: ${columns} to a row (${JSON.stringify(seen)})`,
        );
        await board.context().close();

        const dynasty = await open("dynasty/", width);
        await dynasty.getByRole("button", { name: "Check a trade" }).click();
        await dynasty
            .getByRole("button", { name: /^Add a pick/ })
            .first()
            .click();
        await dynasty.locator(".otdy-pick select").first().waitFor();
        // How far the widest choice of each drop-down is from fitting, its arrow included.
        const cut = await dynasty.locator(".otdy-pick select").evaluateAll((all) =>
            all.flatMap((select) => {
                const style = globalThis.getComputedStyle(select);
                const pen = document.createElement("canvas").getContext("2d");
                pen.font = style.font;
                const right = parseFloat(style.paddingRight);
                // The arrow sits in the padding where the page draws its own.
                const room =
                    select.clientWidth - parseFloat(style.paddingLeft) - Math.max(right, 18);
                return [...select.options]
                    .filter((option) => pen.measureText(option.text).width > room)
                    .map((option) => `"${option.text}" in ${select.clientWidth} px`);
            }),
        );
        check(cut.length === 0, `dynasty at ${width}: every pick choice can be read ${cut}`);
        await dynasty.context().close();
    }

    // A tablet held upright: Practice and Account are as wide as the page.
    for (const [path, cards] of [
        ["practice/", ".otp-setup"],
        ["account/", ".ots-card"],
    ]) {
        const page = await open(path, 820);
        await page.locator(cards).first().waitFor();
        const seen = await page.evaluate((cards) => {
            const { clientWidth, scrollWidth } = document.documentElement;
            const width = (one) => Math.round(document.querySelector(one).clientWidth);
            return {
                card: width(cards),
                page: width(".ots-header"),
                over: scrollWidth - clientWidth,
            };
        }, cards);
        check(
            seen.card >= seen.page - 4 && seen.over === 0,
            `${path} at 820: as wide as the page (${JSON.stringify(seen)})`,
        );
        await page.context().close();
    }

    // This week with both kinds of moves: from 1200 px the pickups stand beside the lineup's,
    // no starter is alone in his row, and what is on the screen stays where it is when the
    // pickups come in after the lineup.
    for (const width of [1024, 1200, 1366, 1920]) {
        const page = await open("league/", width, () => {
            const league = { leagueId: "1180208371531350016", username: "someone" };
            const kept = { token: "k".repeat(24), draftId: null, slots: {} };
            globalThis.localStorage.setItem("ontheclock.dashboard.v1", JSON.stringify(kept));
            globalThis.localStorage.setItem("ontheclock.league.v1", JSON.stringify(league));
            globalThis.localStorage.setItem("ontheclock.league.platform.v1", "sleeper");
        });
        let send = () => undefined;
        const asked = new Promise((resolve) => (send = resolve));
        await page.route("**/api/v1/sleeper/leagues/**", async (route) => {
            const { pathname } = new URL(route.request().url());
            if (pathname.endsWith("/lineup")) return route.fulfill({ json: lineupAdvice() });
            // Tuesday to Thursday a place is held for last week's line until this answers. With
            // no line to give, its leaving would be read as the pickups moving the page.
            if (pathname.endsWith("/last-week"))
                return route.fulfill({ json: { week: 8, lastWeek: LAST_WEEK } });
            if (!pathname.endsWith("/waivers")) return route.fulfill({ status: 404, body: "{}" });
            await asked;
            return route.fulfill({ json: waiverAdvice() });
        });
        await page.reload();
        await page.locator(".otl-job").first().waitFor();
        const places = () =>
            page.evaluate(() =>
                // Around the league stands under the jobs, which grow by their foot lines.
                [
                    ...document.querySelectorAll(
                        ".otl-weekpage h2:not(#otl-around-title), .otl-faces",
                    ),
                ].map((one) => ({
                    what: one.textContent.slice(0, 20),
                    top: Math.round(one.getBoundingClientRect().top),
                })),
            );
        const before = await places();
        send();
        await page
            .locator(".otl-job-title", { hasText: /^(Add|Claim) / })
            .first()
            .waitFor();
        const after = await places();
        const seen = await page.evaluate(() => {
            const faces = [...document.querySelectorAll(".otl-faces li")];
            const rows = Object.values(
                Object.groupBy(faces, (one) => Math.round(one.getBoundingClientRect().top)),
            ).map((row) => row.length);
            return {
                rows,
                order: [...document.querySelectorAll(".otl-weekpage h2")].map(
                    (one) => one.textContent,
                ),
            };
        });
        if (width < 1200) {
            check(!seen.order.includes("Pickups"), `This week at ${width}: one list of moves`);
        } else {
            const [pickups, starters] = ["Pickups", "Your starters"].map((one) =>
                seen.order.indexOf(one),
            );
            check(
                pickups > 0 && starters > pickups,
                `This week at ${width}: lineup, pickups, starters (${seen.order})`,
            );
            check(
                Math.max(...seen.rows) - Math.min(...seen.rows) <= 1,
                `This week at ${width}: even rows of starters (${seen.rows})`,
            );
            const moved = before.filter(
                (one) => !after.some((now) => now.what === one.what && now.top === one.top),
            );
            check(
                moved.length === 0,
                `This week at ${width}: nothing moves when the pickups arrive (${JSON.stringify(moved)})`,
            );
        }
        await page.context().close();
    }

    const old = await open("strategies/", 390, () => {
        for (const name of ["toSorted", "toReversed", "toSpliced", "with", "findLast"])
            delete Array.prototype[name];
        delete Array.prototype.findLastIndex;
    });
    await old.locator(".otg-row > summary").first().waitFor();
    check(true, "strategies opens without the newer list methods (iOS 15)");
    await old.context().close();
    console.log("e2e: widths ok");
} finally {
    await browser.close();
    server.close();
    server.closeAllConnections();
    clearTimeout(watchdog);
}
