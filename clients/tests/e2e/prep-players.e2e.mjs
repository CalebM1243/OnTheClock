// The player view on the prep pages (#1375): the tier list, Keepers, Scouting and Dynasty,
// in a real Chromium on a phone and a desktop, dark and light. A tap on a player opens what
// the page already knows of him with no request for him; Back closes it and stays on the page.
//
//   npm run build:dashboard && node tests/e2e/prep-players.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each.
import { mkdirSync, mkdtempSync, readFileSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-prep-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const boardPlayer = (n) => ({
    playerId: `${n}`,
    name: ["Amon-Ra St. Brown", "Player Number", "Jo Li"][n % 3] + n,
    position: ["QB", "RB", "WR", "TE"][n % 4],
    team: "KC",
    points: 300 - n,
    value: 120 - n * 3,
    valueRank: n,
    overallTier: Math.ceil(n / 4),
    positionTier: 1,
    adp: n + (n % 3) * 9, // "1.02", "2.10": as wide as they get
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: 5 + (n % 10),
});
const BOARD = {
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
    players: Array.from({ length: 12 }, (_, i) => boardPlayer(i + 1)),
};
const DYNASTY = {
    format: "1qb",
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "ppr startups",
    players: Array.from({ length: 12 }, (_, i) => ({
        playerId: `${i + 1}`,
        name: `Player Number${i + 1}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        place: i + 1,
        value: 300 - i * 10,
    })),
    picks: [],
    margins: [],
    evenLead: 0.1,
};

const json = (body) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
});

const PAGES = [
    {
        name: "tier-list",
        path: "board/",
        tap: ".otb-row .ot-tap",
        // The same facts take the same room (#1433): no row of a tier is higher than another.
        async act(page) {
            await page.locator(".otb-row").first().waitFor();
            const uneven = await page.evaluate(() =>
                [...document.querySelectorAll(".otb-rows")]
                    .map((tier) => [
                        ...new Set(
                            [...tier.querySelectorAll(".otb-row")]
                                .filter((row) => row.querySelector(".otb-badge") === null)
                                .map((row) => Math.round(row.getBoundingClientRect().height)),
                        ),
                    ])
                    .filter((heights) => heights.length > 1),
            );
            check(uneven.length === 0, `tier list: rows of one height ${JSON.stringify(uneven)}`);
            // A bye (#2105) never adds a line to a row.
            const grown = await page.evaluate(() => {
                const heights = () =>
                    [...document.querySelectorAll(".otb-row")].map((row) =>
                        Math.round(row.getBoundingClientRect().height),
                    );
                const shown = heights();
                const byes = [...document.querySelectorAll(".otb-bye")];
                for (const bye of byes) bye.style.display = "none";
                const without = heights();
                for (const bye of byes) bye.style.display = "";
                return shown.filter((height, at) => height > without[at]).length;
            });
            check(grown === 0, `tier list: ${grown} rows grow for the bye`);
        },
        // Before the season the view also places him among his position (#1967).
        async inside(sheet, problems) {
            await sheet.locator(".otv-standing .otv-drop-chart").waitFor();
            const next = sheet.locator(".otv-near button").first();
            const name = (await next.locator(".otv-near-name").innerText()).split("\n")[0];
            await next.click();
            const now = await sheet.locator("h2").innerText();
            if (!name.startsWith(now)) problems.push(`stepped to ${now}, not ${name}`);
            const focused = await sheet.evaluate(() => globalThis.document.activeElement?.id);
            if (focused !== "otv-name") problems.push("his name has no focus");
        },
        routes: {
            "**/api/v1/board?**": json(BOARD),
            "**/api/v1/board/notes": json([]),
        },
    },
    {
        // The comparison (#2065), from the same player view: three players, then Back.
        name: "compare",
        path: "board/",
        tap: ".otb-row .ot-tap",
        routes: {
            "**/api/v1/board?**": json(BOARD),
            "**/api/v1/board/notes": json([]),
        },
        compare: true,
    },
    {
        // Pasting your own rankings (#2069), from My notes: the text, then what was found.
        name: "paste",
        path: "board/",
        tap: ".otb-row .ot-tap",
        routes: {
            "**/api/v1/board?**": json(BOARD),
            "**/api/v1/board/notes": json([]),
            "**/api/v1/board/notes/order": json({ players: [] }),
        },
        paste: true,
    },
    {
        name: "keepers",
        path: "keepers/",
        tap: ".otk-list .ot-tap",
        routes: {
            "**/api/v1/keepers/players?**": json([
                { playerId: "1", name: "Player Number1", position: "RB", team: "KC" },
            ]),
        },
        async act(page) {
            await page.getByLabel("Add a player (type a name)").fill("Player");
            await page
                .getByRole("button", { name: /Player Number1/ })
                .first()
                .click();
        },
    },
    {
        name: "scouting",
        path: "scouting/",
        tap: ".osc-first .ot-tap",
        setup: { source: { kind: "sleeper", id: "1180208371531350016" } },
        routes: {
            "**/api/v1/sleeper/leagues/**": {
                status: 200,
                contentType: "application/json",
                body: readFileSync(new URL("../fixtures/scouting-report.json", import.meta.url)),
            },
        },
    },
    {
        name: "dynasty",
        path: "dynasty/",
        tap: ".otdy-list .ot-tap",
        routes: { "**/api/v1/dynasty/**": json(DYNASTY) },
    },
];

/** Open the comparison, add a third, check the layout, at large text too, and close it. */
async function compare(page, { device, settings, scheme, problems }) {
    await page.getByRole("button", { name: "Compare" }).click();
    const sheet = page.locator("dialog.otb-cmp");
    await sheet.getByRole("button", { name: "Add a third" }).click();
    await sheet.getByRole("searchbox").fill("player");
    await sheet.locator(".otb-find li button").first().click();
    await sheet.locator('[role="columnheader"]').nth(2).waitFor();
    await page.waitForTimeout(500);
    problems.push(...(await pageProblems(page, "dialog.otb-cmp", settings)));
    if (SHOTS !== null)
        await page.screenshot({ path: join(SHOTS, `compare-${device}-${scheme}.png`) });
    // A name over a column opens that player over the sheet, and closing comes back to it.
    await sheet.locator('[role="columnheader"] .ot-tapname').first().click();
    const view = page.locator("dialog.otv");
    await view.waitFor();
    await page.keyboard.press("Escape");
    await view.waitFor({ state: "detached" });
    if (!(await sheet.isVisible())) problems.push("closing a player closed the comparison too");
    await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
    const wide = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
    if (wide > 1) problems.push(`scrolls sideways by ${wide}px at large text`);
    if (SHOTS !== null)
        await page.screenshot({ path: join(SHOTS, `compare-large-${device}-${scheme}.png`) });
    await page.keyboard.press("Escape");
    await sheet.waitFor({ state: "detached" });
    const back = await page.evaluate(() => globalThis.document.activeElement?.className);
    if (back !== "ot-tap") problems.push(`focus went to ${back}, not the row`);
    if (!page.url().endsWith("/app/board/")) problems.push(`Escape left the page: ${page.url()}`);
}

/** Open the sheet from My notes, paste three lines, look over both steps and close it. */
async function paste(page, { device, settings, scheme, problems }) {
    await page.getByRole("button", { name: /My notes/ }).click();
    const open = page.getByRole("button", { name: "Paste your own rankings" });
    await open.click();
    const sheet = page.locator("dialog.otb-paste");
    const look = async (step) => {
        await page.waitForTimeout(500);
        problems.push(...(await pageProblems(page, "dialog.otb-paste", settings)));
        const wide = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
        if (wide > 1) problems.push(`${step} scrolls sideways by ${wide}px`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `paste-${step}-${device}-${scheme}.png`) });
    };
    await sheet.locator("textarea").waitFor();
    await look("text");
    await sheet.locator("textarea").fill("1. Jo Li1\n2. Player Number4\n3. Nobody Anyone, RB - KC");
    await sheet.getByRole("button", { name: "Find the players" }).click();
    await sheet.getByRole("button", { name: "Save" }).waitFor();
    await look("found");
    await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
    await look("large");
    await page.keyboard.press("Escape");
    await sheet.waitFor({ state: "detached" });
    if (!(await open.evaluate((button) => button === globalThis.document.activeElement)))
        problems.push("focus did not return to the button");
}

async function tour(browser, base, spec, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const asked = [];
    try {
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
        for (const [pattern, answer] of Object.entries(spec.routes))
            await page.route(pattern, (route) => route.fulfill(answer));
        // The Board's view asks for one thing, how his average pick has moved (#2117).
        page.on("request", (r) => {
            const url = r.url();
            const moves = spec.path === "board/" && url.includes("/average-picks?");
            if (/\/api\/v1\/.*\/players\/\d/.test(url) && !moves) asked.push(url);
        });
        await page.addInitScript((setup) => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            if (setup)
                globalThis.localStorage.setItem("ontheclock.setup.v1", JSON.stringify(setup));
        }, spec.setup ?? null);
        await page.goto(`${base}/app/${spec.path}`);
        await spec.act?.(page);
        const tap = page.locator(spec.tap).first();
        await tap.waitFor();
        if (spec.paste) {
            await paste(page, { device, scheme, settings, problems });
            return problems.map((line) => `${spec.name} ${device} ${scheme}: ${line}`);
        }
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `${spec.name}-${device}-${scheme}.png`) });
        if ((await page.locator(":is(button, a, label, summary) :is(button, a)").count()) > 0)
            problems.push("a button inside a button");
        await tap.click();
        const sheet = page.locator("dialog.otv");
        await sheet.locator("h2").waitFor();
        if (spec.compare) {
            await compare(page, { device, settings, scheme, problems });
            return problems.map((line) => `${spec.name} ${device} ${scheme}: ${line}`);
        }
        await page.waitForTimeout(500); // the sheet slides and fades in
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        if (SHOTS !== null)
            await page.screenshot({
                path: join(SHOTS, `${spec.name}-open-${device}-${scheme}.png`),
            });
        await spec.inside?.(sheet, problems);
        await page.goBack();
        await sheet.waitFor({ state: "detached" });
        if (!page.url().includes(spec.path)) problems.push("Back left the page");
        await tap.click();
        await sheet.locator("h2").waitFor();
        // Leaving takes a moment only, which a slow machine misses: the page notes it itself.
        await sheet.evaluate((view) => {
            new globalThis.MutationObserver(() => {
                globalThis.sawLeaving = true;
            }).observe(view, { attributeFilter: ["data-leaving"] });
        });
        await page.keyboard.press("Escape");
        await page.keyboard.press("Escape"); // a second close has nothing left to do
        await sheet.waitFor({ state: "detached" });
        if (!(await page.evaluate(() => globalThis.sawLeaving === true)))
            problems.push("the view is gone at once, without leaving");
        if (!page.url().includes(spec.path)) problems.push("closing twice left the page");
        if (asked.length > 0) problems.push(`the view asked the server: ${asked[0]}`);
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await context.close();
    }
    return problems.map((line) => `${spec.name} ${device} ${scheme}: ${line}`);
}

const NARROW = { ...PHONE, viewport: { width: 320, height: 640 } };

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const problems = [];
        for (const spec of PAGES)
            for (const [device, settings] of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
                // Three players share 320 px (#2065).
                ...(spec.compare || spec.paste ? [["narrow", NARROW]] : []),
            ])
                for (const scheme of ["dark", "light"])
                    problems.push(...(await tour(browser, base, spec, device, settings, scheme)));
        check(
            problems.length === 0,
            `the player view works on the prep pages${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
