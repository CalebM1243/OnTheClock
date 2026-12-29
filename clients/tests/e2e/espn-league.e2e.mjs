// Every League page of an ESPN league (issue #1927), and the pages outside League that
// answer for it, on a phone and a laptop: each opens,
// shows no error and nothing unfinished ("undefined", "Team undefined", a bare player
// number), every row that opens does open with something in it, the server is asked nothing
// the made-up league has no answer for, and nothing is wider than the screen.
//
//   npm run build:dashboard && node tests/e2e/espn-league.e2e.mjs
//
// The league is league-fixture.mjs's `espnLeague`: the real server's answers for made-up
// teams and players (backend/tests/espn_e2e_league.py), numbered as ESPN numbers them.
// OTC_SHOTS=<folder> also saves a screenshot of every page. Nothing reaches the internet,
// every wait has a limit, and the run is stopped after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { espnLeague } from "./league-fixture.mjs";
import { SILHOUETTE } from "./trades-fixture.mjs";

const LAPTOP = { viewport: { width: 1366, height: 768 } };
const SHOTS = process.env.OTC_SHOTS ?? null;
const league = espnLeague();

/** The pages, by the name their button has (under More for most), and words that are on
 * each once its answer is drawn. */
const PAGES = [
    ["Lineup", /Best lineup/],
    ["This week", /Alden|Your Team/],
    ["Waivers", /waiver moves/i],
    ["Trades", /Find a trade/],
    // A week is being played: the page opens on the standings if its scores hold.
    ["Standings", /Week 11, if scores hold/],
    ["Weeks ahead", /usual game/],
    ["All rosters", /expected points over/],
    ["Week by week", /Every score/],
    ["Playoff odds", /Playoff/],
    ["Luck", /Luck/],
    ["Power rankings", /Paper Lanterns/],
    ["Trades and pickups", /League leaderboard/],
    ["Season recap", /Awards so far, after week/],
    ["Week recap", /Awards/],
    ["League rules", /Different from most leagues|Your league's rules/],
    ["League history", /For the record/],
    // Opened from Waivers.
    ["All players", /Points scored in weeks/],
];

/** What no page may show: an unfinished word, or an ESPN number where a name belongs. */
const UNFINISHED = /\bundefined\b|\bNaN\b|\bnull\b|Team undefined|\[object|-160\d\d|\b9[0-9]{4}\b/;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

async function open(browser, base, settings) {
    const context = await browser.newContext(settings);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const unanswered = [];
    await page.clock.install({ time: new Date(league.now) });
    // The walk's mouse rests wherever it last pressed. A name that comes under it shows the
    // small card (#2227), which asks for a player the walk never opened and the made-up
    // league may hold no view of: on a slow machine only, so no mouse rests here.
    await page.addInitScript(() => {
        const match = globalThis.matchMedia.bind(globalThis);
        globalThis.matchMedia = (query) =>
            match(query === "(hover: hover) and (pointer: fine)" ? "not all" : query);
    });
    await page.route(/sleepercdn\.com|espncdn\.com/, (route) =>
        route.request().url().includes(`/${league.noPicture}.png`)
            ? route.fulfill({ status: 404, body: "" })
            : route.fulfill({ status: 200, contentType: "image/svg+xml", body: SILHOUETTE }),
    );
    await page.route("**/api/v1/**", (route) => {
        const url = new URL(route.request().url());
        // Phone alerts are off on this server; anything else not about the league isn't here.
        const body =
            url.pathname === "/api/v1/alerts"
                ? { available: false }
                : league.answer(url.pathname + url.search);
        const asks = /\/leagues\/|\/rewind|\/nfl\/roles|\/touchdown-luck/.test(url.pathname);
        const status = body !== null ? 200 : asks ? 404 : 503;
        if (status === 404) unanswered.push(url.pathname + url.search);
        return route.fulfill({
            status,
            contentType: "application/json",
            body: JSON.stringify(body ?? { detail: "Not in this test." }),
        });
    });
    await page.addInitScript((leagueId) => {
        const store = globalThis.localStorage;
        const put = (key, value) => store.setItem(key, value);
        put(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        put("ontheclock.league.platform.v1", "espn");
        put("ontheclock.league.espn.v1", leagueId);
    }, league.leagueId);
    await page.goto(`${base}/league/`);
    return { context, page, unanswered };
}

async function openTab(page, label) {
    if (label === "All players") {
        await openTab(page, "Waivers");
        return page.getByRole("button", { name: label, exact: true }).click();
    }
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("button", { name: label, exact: true }).click();
}

/** The page as it stands: nothing unfinished, no error, nothing wider than the screen. */
async function faultsOf(page, width) {
    const found = await page.evaluate(() => ({
        said: [
            document.body.innerText,
            ...[...document.querySelectorAll("[aria-label]")].map((el) =>
                el.getAttribute("aria-label"),
            ),
        ].join("\n"),
        wide: document.documentElement.scrollWidth,
        // A card that holds more than it is wide cuts it off, and the page stays as it was.
        cut: [...document.querySelectorAll(".ots-card")]
            .filter((card) => card.checkVisibility() && card.scrollWidth > card.clientWidth + 1)
            .filter(
                (card) => !["auto", "scroll"].includes(globalThis.getComputedStyle(card).overflowX),
            )
            .map(
                (card) =>
                    `"${card.querySelector("h2, h3, summary")?.textContent}" is ${card.scrollWidth - card.clientWidth} px wider than its card`,
            ),
    }));
    const faults = [];
    const odd = UNFINISHED.exec(found.said);
    if (odd !== null)
        faults.push(
            `it says "${found.said.slice(Math.max(0, odd.index - 40), odd.index + 40).replaceAll("\n", " ")}"`,
        );
    if ((await page.getByRole("button", { name: /^Try again/ }).count()) > 0)
        faults.push(
            `a Try again row: ${await page
                .getByRole("button", { name: /^Try again/ })
                .first()
                .locator("..")
                .innerText()}`,
        );
    if ((await page.getByRole("alert").filter({ hasText: /\S/ }).count()) > 0)
        faults.push(`an alert: ${await page.getByRole("alert").first().innerText()}`);
    faults.push(...found.cut);
    if (found.wide > width + 1) faults.push(`${found.wide} px wide on a ${width} px screen`);
    return faults;
}

/** Opens every row and fold of the page, and says which opened to nothing. */
async function openRows(page) {
    const empty = await page.locator("#app").evaluate(async (app) => {
        const later = () => new Promise((done) => globalThis.requestAnimationFrame(() => done()));
        const found = [];
        const skip = "header, nav, .otl-bar, [role=group][aria-label=Section]";
        const rows = [
            ...app.querySelectorAll('button[aria-expanded="false"], details:not([open]) > summary'),
        ];
        for (const row of rows) {
            if (row.closest(skip) !== null || !row.checkVisibility()) continue;
            const name = (row.getAttribute("aria-label") ?? row.textContent).trim().slice(0, 60);
            const box =
                row.tagName === "SUMMARY" ? row.parentElement : row.closest("li, section, div");
            const before = box.textContent.length;
            row.click();
            await later();
            await later();
            const opened =
                row.tagName === "SUMMARY" ? box.open : row.getAttribute("aria-expanded") === "true";
            if (!opened || box.textContent.length < before) found.push(`"${name}" did not open`);
            else if (row.tagName === "SUMMARY" && box.textContent.length === row.textContent.length)
                found.push(`"${name}" opened to nothing`);
        }
        return found;
    });
    // What an opened row asks the server for has arrived.
    await page.waitForLoadState("networkidle");
    return empty;
}

/** The player's view over the page: it has something in it, nothing unfinished, its game log
 * opens and lists weeks. Closed again. */
async function playerView(page, tap, width, log = true) {
    await tap.click();
    const sheet = page.locator("dialog.otv");
    await sheet.getByRole("heading").first().waitFor();
    await page.waitForLoadState("networkidle");
    if (log) {
        await sheet.locator("summary", { hasText: "Game log" }).click();
        await sheet.locator(".otv-log li").first().waitFor();
    }
    const faults = await faultsOf(page, width);
    await page.keyboard.press("Escape");
    await sheet.waitFor({ state: "hidden" });
    return faults;
}

/** What is said on an ESPN league of a test or a source that was not ESPN's, folds included. */
async function said(page, words) {
    const text = (await page.locator("#app").textContent()).replace(/\s+/g, " ");
    return text.includes(words) ? [] : [`nowhere says "${words}"`];
}

/** What a page has beyond its rows. */
const MORE_ON = {
    async "Week recap"(page, width) {
        // Every game's two lineups and benches, from the answer already read (#2044).
        const shut = page.locator('.otw-open[aria-expanded="false"]');
        while ((await shut.count()) > 0) await shut.first().click();
        await page.locator(".otw-past table").first().waitFor();
        for (const bench of await page.locator(".otw-past summary").all()) await bench.click();
        return faultsOf(page, width);
    },
    async "Weeks ahead"(page, width) {
        // A name on the page opens his view.
        const taps = page.locator("#app .ot-tap").filter({ visible: true });
        return playerView(page, taps.first(), width);
    },
    async "Power rankings"(page, width) {
        // Strength by position: my team, then another.
        const card = page.getByRole("region", { name: "Strength by position" });
        await card.getByText(/^Strongest at /).waitFor();
        await card.getByRole("combobox", { name: "Team" }).selectOption({ index: 1 });
        for (const position of ["QB", "RB", "WR", "TE", "K", "DEF"])
            await card.getByText(position, { exact: true }).waitFor();
        const tested = await said(page, "record did. Not tested on ESPN leagues.");
        return [...tested, ...(await faultsOf(page, width))];
    },
    async "League history"(page) {
        const said = await page.locator("#app").innerText();
        return /Known since \d{4}|once ESPN has decided a final/.test(said)
            ? []
            : ["no word on the missing champions"];
    },
    async "All players"(page, width) {
        const rows = page.locator(".otl-all tbody tr");
        const faults = await playerView(page, rows.first().locator(".ot-tap"), width, false);
        await page.getByRole("button", { name: /^Show more/ }).click();
        await rows.nth(50).waitFor();
        await page.getByLabel("Period").selectOption("season");
        await page.getByText(/^Points scored in weeks 1 to /).waitFor();
        const card = page.getByRole("region", { name: "All players" });
        await card.getByRole("button", { name: "DEF", exact: true }).click();
        await card.getByRole("button", { name: "Free only" }).click();
        await page.waitForLoadState("networkidle");
        const names = await rows.locator("th strong").allInnerTexts();
        if (names.length === 0 || !names.every((name) => name.endsWith("D/ST")))
            faults.push(`free defenses read: ${names.join(", ")}`);
        faults.push(...(await faultsOf(page, width)));
        return faults;
    },
    async Lineup(page, width) {
        // Between two reads of ESPN the score is our own count, and says so.
        await page
            .getByText(/our count/i)
            .filter({ visible: true })
            .first()
            .waitFor();
        const taps = page.locator("#app .ot-tap[data-player]").filter({ visible: true });
        const faults = await playerView(page, taps.first(), width);
        await taps.first().click();
        const sheet = page.locator("dialog.otv");
        await sheet.getByRole("button", { name: "Compare with another player" }).click();
        await sheet.getByLabel(/^Compare .* with$/).fill(league.compared);
        await sheet.getByRole("button", { name: "Look up" }).click();
        await sheet.locator(".otv-cmp-table [role=row]").nth(4).waitFor();
        faults.push(...(await faultsOf(page, width)));
        await page.keyboard.press("Escape");
        await sheet.waitFor({ state: "hidden" });
        return faults;
    },
    async Waivers(page, width) {
        const faults = [];
        const free = page.getByRole("region", { name: /free players/i });
        for (const position of ["QB", "RB", "WR", "TE", "K", "DEF"]) {
            await free.getByRole("button", { name: position, exact: true }).click();
            await page.waitForLoadState("networkidle");
            await free.locator(".ot-tap").first().waitFor();
        }
        // A free defense's view: ESPN numbers it below zero. No games: it is nobody's yet.
        // Those done for the week stand last: the server's own first is the first of them.
        const done = free.locator(".otl-slim[data-gone] .ot-tap").first();
        faults.push(...(await playerView(page, done, width, false)));
        // A man who would help opens on his figures, with the other drops inside.
        await free.locator(".otl-slim-open").first().click();
        await free.getByRole("button", { name: "Drop someone else" }).first().click();
        await page.waitForLoadState("networkidle");
        faults.push(...(await said(page, "Injury news is the status ESPN gives the player")));
        return faults;
    },
    async Trades(page, width) {
        // A phone keeps a roster closed until "Add a player"; a laptop shows both.
        const add = page.getByRole("button", { name: /^Add a player/ });
        while ((await add.count()) > 0) await add.first().click();
        const boxes = page.locator(".otl-trade-players input[type=checkbox]");
        await boxes.first().check();
        await boxes.last().check();
        await page.getByRole("button", { name: "Analyze trade" }).click();
        await page
            .getByText(/^(Better|Worse|About even) for you$/)
            .first()
            .waitFor();
        const tested = await said(page, "change a lot. Not tested on ESPN leagues.");
        return [...tested, ...(await faultsOf(page, width))];
    },
    async Standings(page) {
        const faults = [];
        await page.getByText(/^If scores hold: \d+-\d+/).waitFor();
        await page.getByText(/when your league was last read on ESPN/).waitFor();
        await page.getByRole("button", { name: "Now", exact: true }).click();
        await page.getByRole("heading", { name: "Standings after 10 weeks" }).waitFor();
        const { width } = page.viewportSize();
        const taps = page.locator(".otl-stand .ot-tap");
        const teams = await taps.count();
        if (teams !== 12) faults.push(`${teams} teams open, not 12`);
        const sheet = page.locator("dialog.otm");
        for (let at = 0; at < teams; at += 1) {
            await taps.nth(at).click();
            await sheet.locator(".otl-stand-players li").first().waitFor();
            await page.waitForLoadState("networkidle");
            // Team 4 is the person's: the recorded answers hold its players' views.
            if ((await taps.nth(at).getAttribute("data-team")) === "4") {
                faults.push(...(await faultsOf(page, width)));
                if (SHOTS !== null)
                    await page.screenshot({ path: join(SHOTS, `team-view-${width}.png`) });
                // A player of theirs opens over the team, and Escape closes one layer.
                await sheet.locator(".otl-stand-players .ot-tap").first().click();
                await page.locator("dialog.otv:not(.otm)").waitFor();
                await page.keyboard.press("Escape");
                await page.locator("dialog.otv:not(.otm)").waitFor({ state: "hidden" });
                if (!(await sheet.isVisible())) faults.push("Escape closed both views");
                await page.goBack();
            } else await page.keyboard.press("Escape");
            await sheet.waitFor({ state: "hidden" });
        }
        return faults;
    },
};

async function walk(browser, base, device, settings) {
    const { context, page, unanswered } = await open(browser, base, settings);
    const problems = [];
    const { width } = settings.viewport;
    try {
        for (const [label, shown] of PAGES) {
            try {
                await openTab(page, label);
                await page.getByText(shown).filter({ visible: true }).first().waitFor();
                await page.waitForLoadState("networkidle");
                const faults = await faultsOf(page, width);
                faults.push(...(await openRows(page)), ...(await faultsOf(page, width)));
                faults.push(...((await MORE_ON[label]?.(page, width)) ?? []));
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `espn-${device}-${label.replaceAll(" ", "-")}.png`),
                        fullPage: true,
                    });
                problems.push(...new Set(faults.map((fault) => `${label}: ${fault}`)));
            } catch (error) {
                problems.push(`${label}: ${error.message.split("\n").slice(0, 4).join(" ")}`);
            }
        }
    } finally {
        await context.close();
    }
    problems.push(...unanswered.map((path) => `no answer for ${path}`));
    return problems.map((line) => `${device}: ${line}`);
}

/** Playoff odds once the playoffs have started: the bracket, with one-week rounds and with
 * two-week ones, every round of it. */
async function bracketWalk(browser, base, device, settings, name, weeks) {
    const { context, page, unanswered } = await open(browser, base, settings);
    const { width } = settings.viewport;
    const problems = [];
    try {
        await page.route("**/playoff-odds*", (route) =>
            route.fulfill({
                contentType: "application/json",
                body: JSON.stringify(league.playoffs[name]),
            }),
        );
        await openTab(page, "Playoff odds");
        const bracket = page.getByRole("list", { name: "Playoff bracket" });
        await bracket.waitFor();
        await page.waitForLoadState("networkidle");
        problems.push(...(await faultsOf(page, width)));
        // A phone shows a round at a time, a laptop all of them.
        const rounds = page.getByRole("group", { name: "Rounds" }).getByRole("button");
        for (let i = 0; i < (await rounds.count()); i += 1) {
            await rounds.nth(i).click();
            problems.push(...(await faultsOf(page, width)));
        }
        const said = await bracket.innerText();
        if (!weeks.every((words) => said.includes(words)))
            problems.push(`the bracket lacks one of ${weeks.join(", ")}`);
        if (SHOTS !== null)
            await page.screenshot({
                path: join(SHOTS, `espn-${device}-${name}.png`),
                fullPage: true,
            });
    } catch (error) {
        problems.push(error.message.split("\n").slice(0, 4).join(" "));
    } finally {
        await context.close();
    }
    problems.push(...unanswered.map((path) => `no answer for ${path}`));
    return [...new Set(problems)].map((line) => `${device}: ${name}: ${line}`);
}

/** The pages outside League that answer for the chosen ESPN league (and its finished
 * season): the address, what to press first, and words that are on it once drawn. */
const OUTSIDE = [
    // His players are marked, from the same answer every page asks (#2262).
    ["Touchdown luck", "/touchdowns/", null, /^Yours$/],
    // His league's teams are named beside each player.
    ["Playing time", "/roles/", null, /Night Shift/],
    ["Your past draft", "/rewind/", /Sunday Made-Up League/, /a week following the advice/],
    [
        "Best possible draft",
        `/hindsight/?site=espn&draft=${league.leagueId}&season=2026`,
        null,
        /You could have had/,
    ],
];

async function outsideWalk(browser, base, device, settings) {
    const { context, page, unanswered } = await open(browser, base, settings);
    const { width } = settings.viewport;
    const problems = [];
    try {
        for (const [label, path, press, shown] of OUTSIDE) {
            try {
                await page.goto(`${base}${path}`);
                if (press !== null) await page.getByRole("button", { name: press }).first().click();
                await page.getByText(shown).filter({ visible: true }).first().waitFor();
                await page.waitForLoadState("networkidle");
                const faults = await faultsOf(page, width);
                faults.push(...(await openRows(page)), ...(await faultsOf(page, width)));
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `espn-${device}-${label.replaceAll(" ", "-")}.png`),
                        fullPage: true,
                    });
                problems.push(...new Set(faults.map((fault) => `${label}: ${fault}`)));
            } catch (error) {
                problems.push(`${label}: ${error.message.split("\n").slice(0, 4).join(" ")}`);
            }
        }
    } finally {
        await context.close();
    }
    problems.push(...unanswered.map((path) => `no answer for ${path}`));
    return problems.map((line) => `${device}: ${line}`);
}

/** "Your players", of two ESPN leagues. */
async function yourPlayers(browser, base, device, settings) {
    const { context, page, unanswered } = await open(browser, base, settings);
    const { width } = settings.viewport;
    const problems = [];
    try {
        await page.goto(`${base}/league/#leagues`);
        await page.getByRole("button", { name: "Your players" }).click();
        await page.getByText("Counted 2 of 2 leagues").waitFor();
        await page.getByRole("heading", { name: "Cheer for" }).waitFor();
        problems.push(...(await openRows(page)), ...(await faultsOf(page, width)));
        const held = await page.locator(".olp-held").first().innerText();
        if (!held.includes("2")) problems.push(`the first row says "${held}"`);
        if (SHOTS !== null)
            await page.screenshot({
                path: join(SHOTS, `espn-${device}-Your-players.png`),
                fullPage: true,
            });
    } catch (error) {
        problems.push(error.message.split("\n").slice(0, 4).join(" "));
    } finally {
        await context.close();
    }
    problems.push(...unanswered.map((path) => `no answer for ${path}`));
    return problems.map((line) => `${device}: Your players: ${line}`);
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(
    join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard"),
);
const base = `http://127.0.0.1:${server.address().port}`;
try {
    const devices = [
        ["phone", PHONE],
        ["laptop", LAPTOP],
    ];
    const problems = (
        await Promise.all(
            devices.flatMap(([device, settings]) => [
                walk(browser, base, device, settings),
                yourPlayers(browser, base, device, settings),
                outsideWalk(browser, base, device, settings),
                bracketWalk(browser, base, device, settings, "playoffs", ["Week 15", "Week 17"]),
                bracketWalk(browser, base, device, settings, "two-week-playoffs", [
                    "Weeks 14 and 15, after week 1 of 2",
                    "Weeks 16 and 17",
                ]),
            ]),
        )
    ).flat();
    check(
        problems.length === 0,
        `every page of an ESPN league opens whole${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
    );
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
