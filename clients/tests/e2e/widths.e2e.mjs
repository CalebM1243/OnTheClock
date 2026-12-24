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
    for (const width of [390, 521, 568, 600, 700, 768, 1024, 1280]) {
        const board = await open("board/", width);
        await board.locator(".otb-tier .otb-main").first().waitFor();
        const names = await board
            .locator(".otb-tier .otb-main")
            .evaluateAll((all) => Math.min(...all.map((e) => e.getBoundingClientRect().width)));
        check(names >= 120, `board at ${width}: names have ${Math.round(names)} px`);
        await board.context().close();

        const dynasty = await open("dynasty/", width);
        await dynasty.locator(".otdy-pick select").first().waitFor();
        // How far the widest choice of each drop-down is from fitting, its arrow included.
        const cut = await dynasty.locator(".otdy-pick select").evaluateAll((all) =>
            all.flatMap((select) => {
                const style = globalThis.getComputedStyle(select);
                const pen = document.createElement("canvas").getContext("2d");
                pen.font = style.font;
                const room =
                    select.clientWidth -
                    parseFloat(style.paddingLeft) -
                    parseFloat(style.paddingRight) -
                    18; // the arrow
                return [...select.options]
                    .filter((option) => pen.measureText(option.text).width > room)
                    .map((option) => `"${option.text}" in ${select.clientWidth} px`);
            }),
        );
        check(cut.length === 0, `dynasty at ${width}: every pick choice can be read ${cut}`);
        await dynasty.context().close();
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
