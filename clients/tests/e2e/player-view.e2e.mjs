// The player view in a real Chromium, on a phone and a desktop, dark and light: a tap on a
// player's name on Lineup or Waivers opens it, on This week only his picture does (the rest
// of the row opens its tab), Back closes it, and it passes the checks of audit.mjs. A name
// typed into site search opens Waivers, looks him up and opens his view. The view has its own
// address, and Previous and Next walk the list it was opened from.
//
//   npm run build:dashboard && node tests/e2e/player-view.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import {
    freePlayer,
    otherPlayer,
    lineupAdvice,
    playerView,
    waiverAdvice,
} from "./league-fixture.mjs";

import { headline } from "./newer-answers.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const LEAGUE = "1180208371531350016";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after four minutes, giving up");
    process.exit(2);
}, 240_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** The server's answer to a name: one player, on another team. */
const found = () => ({
    player: playerView().ahead.player,
    status: "taken",
    owner: "Gridiron Gang",
    addable: null,
    inReserve: false,
    notes: [],
    weeks: [],
    week: 16,
    thisWeekSource: "",
    laterWeeksSource: "",
    projectionsAt: null,
});

/** What a tapped week's points are made of. */
const parts = () => ({
    week: 15,
    parts: [
        { what: "7 catches", points: 7 },
        { what: "104 receiving yards", points: 10.4 },
        { what: "1 receiving touchdown", points: 6 },
    ],
    total: 23.4,
    differs: true,
});

/** Games missed hurt in earlier seasons, made up: a knee, a week off and a bench week. */
const injuries = () => ({
    playerId: "1",
    newPlayer: false,
    seasons: [2025, 2024, 2023].map((year) => ({
        year,
        weeks: "PPPPPBPHHHPPPPPDPP",
        games: 17,
        hurt: 3,
        other: 0,
        injuries: [{ injury: "Knee", firstWeek: 8, lastWeek: 10 }],
    })),
});

/** Five made-up headlines about him, the first a long one. */
const written = () => ({
    lastRead: new Date().toISOString(),
    next: null,
    headlines: Array.from({ length: 5 }, (_, n) =>
        headline(
            n,
            n === 0
                ? "He is out for the season after a knee injury in the fourth quarter on Sunday, the club's head coach says before practice on Monday morning"
                : `Headline number ${n + 1} about him`,
            [{ playerId: "1", espnId: 1, name: "Him", position: "RB", team: "KC" }],
            2 + n * 9,
        ),
    ),
});

async function openLeague(browser, base, settings, colorScheme, free = false, at = "/league/") {
    const context = await browser.newContext({ ...settings, colorScheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/points")) return json(route, parts());
        if (path.endsWith("/injury-history")) return json(route, injuries());
        if (path.endsWith("/headlines")) return json(route, written());
        if (path.endsWith("/players/4")) return json(route, otherPlayer());
        if (path.includes("/players/")) return json(route, free ? freePlayer().view : playerView());
        if (free && path.endsWith("/swap")) return json(route, freePlayer().swap);
        if (path.endsWith("/player")) {
            const name = new URL(route.request().url()).searchParams.get("name") ?? "";
            const other = name.toLowerCase().startsWith("devon");
            return json(
                route,
                other ? { ...found(), player: otherPlayer().ahead.player } : found(),
            );
        }
        if (path.endsWith("/lineup")) return json(route, lineupAdvice(false));
        if (path.endsWith("/waivers")) return json(route, waiverAdvice());
        return json(route, { detail: "Not in this test." }, 404);
    });
    await page.addInitScript((league) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        globalThis.localStorage.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: league, username: "someone" }),
        );
    }, LEAGUE);
    // The pages are served without their /app/ folder here; search names them with it.
    await page.route("**/app/**", (route) =>
        route.continue({ url: route.request().url().replace("/app/", "/") }),
    );
    await page.goto(base + at);
    if (!at.includes("#")) await page.locator(".otl-job").first().waitFor();
    return page;
}

const tab = (page, name) =>
    page.getByRole("group", { name: "Section" }).getByRole("button", { name, exact: true }).click();

/** Presses the screen where the words are: a button lies stretched over them. */
async function tapWords(page, selector) {
    const words = page.locator(selector).first();
    await words.scrollIntoViewIfNeeded();
    const box = await words.boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
}

/** A button inside a button (or a label or link) can't be reached with a keyboard. */
const nested = (page) =>
    page.locator(":is(button, a, label, summary) :is(button, a, input + button)").count();

async function tour(browser, base, device, settings, scheme) {
    const page = await openLeague(browser, base, settings, scheme);
    const sheet = page.locator("dialog.otv");
    const problems = [];
    try {
        if ((await nested(page)) > 0) problems.push("This week: a button inside a button");
        await page.locator(".otl-job .ot-tap").first().click();
        await sheet.locator(".otv-bars").waitFor();
        await page.waitForTimeout(600); // the sheet fades in: contrast is read once it has
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        // A long season opens at this week, with the last three he played in view.
        const seen = await sheet.locator(".otv-bars").evaluate((bars) => {
            const box = bars.getBoundingClientRect();
            const cols = [...bars.querySelectorAll(".otv-col")].filter((col) => {
                const at = col.getBoundingClientRect();
                return at.left >= box.left - 1 && at.right <= box.right + 1;
            });
            return cols.map((col) => Number(col.querySelector(".otv-wk").textContent));
        });
        if (![13, 14, 15, 16].every((week) => seen.includes(week)) || seen.includes(1))
            problems.push(`the weeks in view when it opens: ${seen.join(", ")}`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `player-${device}-${scheme}.png`) });
        // The game log opens in place, newest week first, and is no wider than the sheet.
        await sheet.locator(".otv-log:not(.otv-path) summary").click();
        const firstLogged = await sheet.locator(".otv-log li").first().innerText();
        if (!firstLogged.startsWith("Week 15")) problems.push(`the log starts at: ${firstLogged}`);
        await sheet.locator(".otv-log li").nth(3).scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        const wide = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
        if (wide > 1) problems.push(`the game log is ${wide}px wider than the sheet`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `log-${device}-${scheme}.png`) });
        // A week's points, tapped, say what they are made of, under its row.
        await sheet.locator(".otv-log .otv-tap-points").first().click();
        await sheet.locator(".otv-parts dl").waitFor();
        await sheet.locator(".otv-parts p").scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        const spread = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
        if (spread > 1) problems.push(`the points' parts are ${spread}px wider than the sheet`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `parts-${device}-${scheme}.png`) });
        // How often he had a good week, under the bars.
        await sheet.locator(".otv-steady-words").scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `good-${device}-${scheme}.png`) });
        // How he is used, under the log: all his games, no wider than the sheet.
        await sheet.getByText("How he is used").click();
        const used = sheet.locator(".otv-usage");
        await used.locator("button").evaluate((button) => button.scrollIntoView({ block: "end" }));
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `used-${device}-${scheme}.png`) });
        await used.getByRole("button", { name: /^Show all/ }).click();
        await used.locator("tbody tr").last().scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        const over = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
        if (over > 1) problems.push(`the usage table is ${over}px wider than the sheet`);
        // Games missed hurt: one line, then a row a season.
        await sheet.locator(".otv-missed summary").click();
        await sheet.locator(".otv-missed > p:last-child").scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        const long = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
        if (long > 1) problems.push(`the injuries are ${long}px wider than the sheet`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `hurt-${device}-${scheme}.png`) });
        // In the news: it comes with the scroll, three first, then the rest.
        const news = sheet.locator(".otv-news");
        await news.getByRole("button", { name: "Show more" }).scrollIntoViewIfNeeded();
        const first = await news.locator("li").count();
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `news-${device}-${scheme}.png`) });
        await news.getByRole("button", { name: "Show more" }).click();
        const all = await news.locator("li").count();
        if (first !== 3 || all !== 5) problems.push(`headlines: ${first}, then ${all}`);
        await news.locator("p").scrollIntoViewIfNeeded();
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        await page.goBack();
        await sheet.waitFor({ state: "detached" });
        if ((await page.locator(".otl-job").count()) === 0) problems.push("Back left the page");
        // The words of a row on This week still open its tab.
        await tapWords(page, ".otl-job-title");
        await page.locator(".otl-lineup[data-wide], .otl-wv").first().waitFor();
        if ((await sheet.count()) > 0) problems.push("a row's words opened the player");
        // On Lineup and Waivers his name opens him, too.
        for (const [name, words] of [
            ["Lineup", ".otl-seat strong"],
            ["Waivers", ".otl-row-words strong"],
        ]) {
            await tab(page, name);
            await tapWords(page, words);
            await sheet.locator(".otv-bars").waitFor();
            await page.keyboard.press("Escape");
            await sheet.waitFor({ state: "detached" });
            if ((await nested(page)) > 0) problems.push(`${name}: a button inside a button`);
        }
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await page.context().close();
    }
    return problems.map((line) => `${device} ${scheme}: ${line}`);
}

/** Compare: another player by name, both side by side, nothing wider than the sheet. */
async function compareTour(browser, base, device, settings, scheme) {
    const page = await openLeague(browser, base, settings, scheme);
    const sheet = page.locator("dialog.otv");
    const problems = [];
    try {
        await page.locator(".otl-job .ot-tap").first().click();
        await sheet.locator(".otv-bars").waitFor();
        await sheet.getByRole("button", { name: "Compare with another player" }).click();
        await sheet.getByLabel(/^Compare .* with$/).fill("Devon Pryce");
        await sheet.getByRole("button", { name: "Look up" }).click();
        await sheet.locator(".otv-cmp-table").waitFor();
        await page.waitForTimeout(400);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        const rows = await sheet.locator(".otv-cmp-table [role=row]").count();
        if (rows < 5) problems.push(`only ${rows} rows compared`);
        const strips = await sheet.locator(".otv-steady-strip").count();
        if (strips !== 2) problems.push(`${strips} strips of good weeks compared`);
        const wide = await sheet.evaluate((box) => box.scrollWidth - box.clientWidth);
        if (wide > 1) problems.push(`the comparison is ${wide}px wider than the sheet`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `compare-${device}-${scheme}.png`) });
        await sheet.getByRole("button", { name: /^Back to / }).click();
        await sheet.locator(".otv-bars").waitFor();
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await page.context().close();
    }
    return problems.map((line) => `${device} ${scheme} compare: ${line}`);
}

/** A free player: whether he helps, with the button to the site still on a short screen. */
async function freeTour(browser, base, device, settings, scheme) {
    const viewport = { ...settings.viewport, height: Math.min(settings.viewport.height, 664) };
    const page = await openLeague(browser, base, { ...settings, viewport }, scheme, true);
    const sheet = page.locator("dialog.otv");
    const problems = [];
    try {
        // Only This week was open, whose list doesn't have him: so he is asked about.
        await page.evaluate(() => {
            const kept = globalThis.localStorage;
            for (const key of Object.keys(kept))
                if (kept.getItem(key).includes('"moves"')) kept.removeItem(key);
        });
        await page.locator(".otl-job .ot-tap").first().click();
        await sheet.getByRole("status", { name: "Would he help you?" }).waitFor();
        await page.waitForTimeout(600);
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        const site = await sheet.getByRole("link", { name: "Open your team" }).boundingBox();
        const end = Math.round(site.y + site.height);
        if (settings.viewport.width === 390 && end > viewport.height)
            problems.push(`the button to the site ends at ${end} px of ${viewport.height}`);
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `free-${device}-${scheme}.png`) });
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await page.context().close();
    }
    return problems.map((line) => `free player, ${device} ${scheme}: ${line}`);
}

/** It moves away before it is gone; a device that asks for less motion sees nothing move,
 * the shade behind it included. */
async function motion(browser, base, reducedMotion) {
    const page = await openLeague(browser, base, { ...PHONE, reducedMotion }, "dark");
    const names = () => page.evaluate(() => document.getAnimations().map((a) => a.animationName));
    const sheet = page.locator("dialog.otv");
    try {
        // Held down, a tab fills in at once: the browser's own box over it is turned off.
        const other = page.locator('.ot-tabbar button:not([aria-pressed="true"])').first();
        const fill = () =>
            other.evaluate((el) => {
                const { backgroundColor, backgroundImage, webkitTapHighlightColor } =
                    globalThis.getComputedStyle(el);
                // The fill is a tint laid over the tab's own color (site/base.ts).
                return [`${backgroundColor} ${backgroundImage}`, webkitTapHighlightColor];
            });
        const [loose] = await fill();
        await other.hover();
        await page.mouse.down();
        const [held, box] = await fill();
        await page.mouse.move(5, 5);
        await page.mouse.up();
        check(loose !== held && box === "rgba(0, 0, 0, 0)", `a held tab fills in (${held})`);
        await page.locator(".otl-job .ot-tap").first().click();
        await sheet.waitFor();
        const coming = await names();
        await sheet.locator(".otv-bars").waitFor();
        await page.waitForTimeout(400);
        const going = await page.evaluate(async () => {
            document.querySelector(".otv-close").click();
            for (let i = 0; i < 20 && !document.querySelector("dialog.otv[data-leaving]"); i++)
                await new Promise((next) => setTimeout(next, 2));
            return document.getAnimations().map((a) => a.animationName);
        });
        await sheet.waitFor({ state: "detached" });
        if (reducedMotion === "reduce")
            check(
                coming.length + going.length === 0,
                `with less motion nothing moves (${[...coming, ...going].join(", ")})`,
            );
        else
            check(
                going.includes("ot-sheet-out") && going.includes("ot-out"),
                `the sheet and its shade leave together (${going.join(", ")})`,
            );
    } finally {
        await page.context().close();
    }
}

/** A name from site search: Waivers opens, he is looked up and his view opens by itself. */
async function search(browser, base) {
    const { name } = playerView().ahead.player;
    const waivers = (page) =>
        page.getByRole("group", { name: "Section" }).getByRole("button", { name: "Waivers" });
    // From another page: the address alone.
    const fresh = await openLeague(
        browser,
        base,
        DESKTOP,
        "dark",
        false,
        "/league/#player/someone",
    );
    try {
        await fresh.locator("dialog.otv .otv-bars").waitFor();
        check(
            (await waivers(fresh).getAttribute("aria-pressed")) === "true" &&
                (await fresh.getByRole("searchbox").inputValue()) === "someone" &&
                /#waivers\/p\/[A-Za-z0-9-]+$/.test(fresh.url()),
            "a searched name's address opens Waivers and his view, under his own address",
        );
    } finally {
        await fresh.context().close();
    }
    // On the League page itself: Ctrl+K, a name, Enter.
    const page = await openLeague(browser, base, DESKTOP, "dark", false, "/app/league/");
    try {
        await page.evaluate(() => (globalThis.stayed = true));
        for (let tries = 0; tries < 20; tries += 1) {
            await page.keyboard.press("Control+k");
            if ((await page.locator("dialog.ot-jump").count()) > 0) break;
            await page.waitForTimeout(250);
        }
        await page.getByRole("combobox", { name: "Search or ask" }).fill("qqq");
        const last = page.locator("dialog.ot-jump [role=option]").last();
        check(
            ((await last.textContent()) ?? "").includes("Look up \u201cqqq\u201d"),
            "search offers to look a typed name up",
        );
        await page.keyboard.press("Enter");
        const sheet = page.locator("dialog.otv");
        await sheet.locator(".otv-bars").waitFor();
        check(
            ((await sheet.getAttribute("aria-label")) ?? (await sheet.textContent())).includes(
                name,
            ),
            "Enter looks him up and opens his view",
        );
        check(
            await page.evaluate(() => globalThis.stayed === true),
            "without loading the page again",
        );
        await page.keyboard.press("Escape");
        await sheet.waitFor({ state: "detached" });
        check(
            (await page.locator(".otl-find .otl-find-state").textContent()) === "On Gridiron Gang",
            "behind the view, the card says where he is",
        );
    } finally {
        await page.context().close();
    }
}

/** His own address: from a Waivers list, on to the next man and the one after, and one Back
 * is the list again, where it was scrolled. */
async function journey(browser, base) {
    const page = await openLeague(browser, base, PHONE, "dark");
    const sheet = page.locator("dialog.otv");
    try {
        await tab(page, "Waivers");
        await page.locator(".otl-rows .ot-tap").first().waitFor();
        // The first list with three players to walk through.
        const first = page
            .locator(":is(ol, ul, table)")
            .filter({ has: page.locator(".ot-tap[data-player]").nth(2) })
            .first()
            .locator(".ot-tap[data-player]")
            .first();
        await first.click();
        await sheet.locator(".otv-bars").waitFor();
        const opened = page.url();
        const before = await page.evaluate(() => globalThis.scrollY);
        check(
            /#waivers\/p\/[A-Za-z0-9-]+$/.test(opened),
            `opening him gives an address (${opened})`,
        );
        for (const place of [2, 3]) {
            await sheet.getByRole("button", { name: "Next", exact: true }).click();
            await sheet.getByText(new RegExp(`^${place} of \\d+$`)).waitFor();
        }
        check(page.url() !== opened && page.url().includes("#waivers/p/"), "Next moves it on");
        await page.waitForTimeout(300);
        const problems = await pageProblems(page, "dialog.otv", PHONE);
        check(problems.length === 0, `with the steps it passes: ${problems.join("; ")}`);
        if (SHOTS !== null) await page.screenshot({ path: join(SHOTS, "steps-phone.png") });
        await page.goBack();
        await sheet.waitFor({ state: "detached" });
        await page.waitForTimeout(300);
        const after = await page.evaluate(() => globalThis.scrollY);
        check(
            !page.url().includes("#") && Math.abs(after - before) <= 2,
            `one Back: ${page.url()}, ${before} to ${after}`,
        );
    } finally {
        await page.context().close();
    }
}

/** A lineup whose first player's game is on, with a long line about it that has no dot to
 * break at (a defense's). */
function playing() {
    const lineup = lineupAdvice(false);
    const [first, ...rest] = lineup.best;
    const { kickoff: _, ...player } = first.player;
    const line = "18 pts allowed, 2 sacks, 2 takeaways, 1 blocked kick, 1 TD";
    const on = { ...player, locked: true, scored: 12.5, line };
    return { ...lineup, best: [{ ...first, player: on }, ...rest] };
}

/** The long line wraps inside its row: the points stay inside the Best lineup card. */
async function longLine(browser, base, device, settings) {
    const page = await openLeague(browser, base, settings, "dark");
    try {
        await page.route("**/api/v1/**/lineup?*", (route) => json(route, playing()));
        await page.reload();
        await tab(page, "Lineup");
        await page.locator(".otl-seat-did").first().waitFor();
        const over = await page
            .locator(".otl-best")
            .evaluate((card) => card.scrollWidth - card.clientWidth);
        check(over <= 1, `a long game line stays in the Best lineup card, ${device} (${over}px)`);
    } finally {
        await page.context().close();
    }
}

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const problems = [];
        for (const [device, settings] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ])
            for (const scheme of ["dark", "light"]) {
                problems.push(...(await tour(browser, base, device, settings, scheme)));
                problems.push(...(await freeTour(browser, base, device, settings, scheme)));
                // Each size once: dark on the two phones, light on the laptop.
                if ((device === "desktop") === (scheme === "light"))
                    problems.push(...(await compareTour(browser, base, device, settings, scheme)));
            }
        check(
            problems.length === 0,
            `the player view opens, closes and passes the checks${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
        await journey(browser, base);
        await longLine(browser, base, "phone", PHONE);
        await longLine(browser, base, "360px", SMALL_PHONE);
        await search(browser, base);
        await motion(browser, base, "no-preference");
        await motion(browser, base, "reduce");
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
