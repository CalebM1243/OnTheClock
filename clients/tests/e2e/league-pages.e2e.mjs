// The dashboard's pages with real-looking data on them, in a real Chromium: every League
// tab (with a made-up 12-team season, and again with the values charts find hardest),
// the keeper page with a plan, a practice draft under way, and the stats and strategies
// pages with the data the server serves. Each on a desktop, a phone and the smallest
// common phone (360 px), checked as in a11y.e2e.mjs: WCAG 2.1 AA with axe-core, target
// sizes, the page fitting the screen's width, and no chart label drawn over another or
// cut off.
//
//   npm run build:dashboard && node tests/e2e/league-pages.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a full-page screenshot of every screen there. Nothing
// reaches the internet: the build is served from 127.0.0.1 and every API call and photo
// is answered by the test. Every wait has a limit, and the whole run is stopped after
// eight minutes.
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve, lanes } from "./audit.mjs";
import {
    lineupAdvice,
    transactionsCard,
    playoffOddsInPlayoffs,
    playoffOddsOver,
    tradeAnalysis,
    tradeIdeas,
    tradeIdeasNamed,
    tradeIdeasWithOffers,
    tradeLeague,
} from "./league-fixture.mjs";
import { LEAGUE, answerAll, json, remember, userLeagues } from "./league-answers.mjs";

// The Lineup card with a spot to fix: its title on a computer, and on a phone.
const FIX_CARD = /^(Fix first|Do now)$/;
const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const DEVICES = [
    ["desktop", DESKTOP],
    ["phone", PHONE],
    ["360px", SMALL_PHONE],
];
const TABS = [
    ["week", "This week", null],
    ["waivers", "Waivers", null],
    ["lineup", "Lineup", "Best lineup"],
    ["moves", "Trades and pickups", "League leaderboard"],
    ["whatif", "What if", null],
    ["regret", "Lineup regret", "Points left on the bench"],
    ["luck", "Luck", null],
    ["standings", "Standings", null],
    ["weeks-ahead", "Weeks ahead", null],
    ["recap", "Season recap", null],
    ["all-league", "All-league team", "First team"],
    ["managers", "Managers", null],
    ["odds", "Playoff odds", null],
    ["draft", "Draft vs reality", null],
    ["rivalries", "Rivalries", null],
    ["league-history", "League history", null],
    ["records", "Record book", "Most points in a week"],
    ["waiver-results", "Waiver results", "Week 7"],
    ["built", "How teams were built", "Every team"],
    ["awards", "Awards", "This season"],
    ["league-rules", "League rules", null],
    ["power", "Power rankings", null],
    ["nfl-games", "NFL games", "On now"],
    ["defenses", "What defenses give up", "points given up"],
    ["who-is-hurt", "Who is hurt", "On your team"],
    ["week-recap", "Week recap", "Awards"],
    ["trade", "Trades", "What this trade changes"],
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after eight minutes, giving up");
    process.exit(2);
}, 480_000);

/** The Lineup answer once your final is over, against 112.8. */
const wonFinal = (points) => ({
    ...lineupAdvice(),
    ...{ week: 17, oddsIfTheyFix: null, holes: [], changes: [], upside: null, closeCalls: [] },
    playoffs: { round: "final", state: "in", lastWeek: true },
    live: {
        ...{ points, opponentPoints: 112.8, left: 0, opponentLeft: 0 },
        ...{ rough: false, unscored: false, ended: false, known: true, asOf: null },
    },
});

/** Table headings with a word split over two lines, as a squeezed column does. */
function brokenHeadings(page) {
    return page.evaluate(() =>
        [...document.querySelectorAll("th")].flatMap((cell) =>
            [...cell.childNodes]
                .filter((node) => node.nodeType === 3)
                .flatMap((node) =>
                    [...node.textContent.matchAll(/[A-Za-z]+/g)].filter((word) => {
                        const range = document.createRange();
                        range.setStart(node, word.index);
                        range.setEnd(node, word.index + word[0].length);
                        return range.getClientRects().length > 1;
                    }),
                )
                .map((word) => `layout: the heading word "${word[0]}" is split over lines`),
        ),
    );
}

/** A phone held sideways: the practice page's panel sits in a box of limited height,
 * so its body must still scroll, however much is in it. */
async function practiceSideways(browser, base) {
    const page = await browser.newPage({ ...PHONE, viewport: { width: 667, height: 375 } });
    page.setDefaultTimeout(WAIT);
    try {
        await answerAll(page, false);
        await page.goto(`${base}/practice/`);
        await remember(page);
        await page.locator(".otp-advice .otc-body").waitFor();
        return await page.evaluate(() => {
            const body = document.querySelector(".otp-advice .otc-body");
            const filler = body.appendChild(document.createElement("div"));
            filler.style.cssText = "height: 900px; flex-shrink: 0";
            body.scrollTop = body.scrollHeight;
            const panel = body.closest(".otc").getBoundingClientRect();
            return body.scrollTop > 0 && body.getBoundingClientRect().bottom <= panel.bottom + 1;
        });
    } finally {
        await page.close();
    }
}

/** Players without a picture whose circle has their club's color: they would look like one
 * of the league's teams. */
function clubDiscs(page) {
    return page.evaluate(() =>
        [...document.querySelectorAll(".op-disc")]
            .filter((disc) => disc.querySelector("img") === null)
            .filter((disc) => {
                const probe = document.createElement("i");
                probe.style.background = "var(--team)";
                disc.append(probe);
                const club = globalThis.getComputedStyle(probe).backgroundColor;
                probe.remove();
                const own = globalThis.getComputedStyle(disc).backgroundColor;
                return club !== "rgba(0, 0, 0, 0)" && own === club;
            })
            .map((disc) => `the circle "${disc.textContent}" has a club's color`)
            .slice(0, 5),
    );
}

/** On a 390 x 844 phone and a 360 x 780 one, the first job on "This week" is in view
 * without scrolling, and the five buttons fit the width (nothing scrolls sideways). */
async function firstJobInView(browser, base) {
    const found = [];
    for (const [device, settings] of [
        ["390 x 844", PHONE],
        ["360 x 780", SMALL_PHONE],
    ]) {
        const page = await browser.newPage(settings);
        page.setDefaultTimeout(WAIT);
        try {
            await answerAll(page, false);
            await page.goto(`${base}/league/`);
            await remember(page);
            await page.reload();
            const job = page.locator(".otl-job").first();
            await job.waitFor();
            // The lineup answer brings the matchup; the waivers can answer first.
            await page.locator(".otl-match").first().waitFor();
            const box = await job.boundingBox();
            const bar = await page.getByRole("group", { name: "Section" }).evaluate((el) => ({
                wide: el.scrollWidth > el.clientWidth + 1,
                buttons: el.querySelectorAll("button").length,
            }));
            const height = settings.viewport.height;
            if (box === null || box.y + box.height > height)
                found.push(`${device}: first job below the fold`);
            // The matchup, every job (up to three; two on the small phone, since a row shows
            // both players) and the one amber button are all in view.
            const most = device === "390 x 844" ? 3 : 2;
            const every = await page.locator(".otl-job").count();
            const all = await page
                .locator(".otl-job")
                .evaluateAll(
                    (els, n) => els.slice(0, n).map((el) => el.getBoundingClientRect().bottom),
                    most,
                );
            const go = await page.locator('.otl-go a[data-kind="primary"]').first().boundingBox();
            const match = await page.locator(".otl-match").first().boundingBox();
            if (match === null || all.some((b) => b > height))
                found.push(`${device}: the matchup or a job is below the fold`);
            if (go === null) found.push(`${device}: no amber button on This week`);
            else if (device === "390 x 844" && go.y + go.height > height && every <= 3)
                found.push(`${device}: the amber button is below the fold`);
            if (bar.wide || bar.buttons !== 5)
                found.push(`${device}: the buttons do not fit (${bar.buttons})`);
        } finally {
            await page.close();
        }
    }
    return found;
}

/** Real-looking team names: each fits the score card whole on a phone, on two lines at most. */
const TEAM_NAMES = [
    "Gravy Boat Captains",
    "The Waiver Wire Wizards",
    "Fourth and Long Shots",
    "Bench Points Champions",
    "Sunday Morning Regrets",
    "Hail Mary Holdings",
    "Two Minute Warnings",
    "Lambs",
    "The Commish's Favorites",
    "Flea Flicker Farmers",
    "Red Zone Rangers",
    "Injured Reserve Kings",
];

/** The score card says both team names whole on a 390 px phone, cuts a name of 40 letters
 * after two lines, and keeps both scores on one line. */
async function wholeNames(browser, base) {
    const found = [];
    for (const label of ["This week", "Lineup"]) {
        const page = await browser.newPage(PHONE);
        page.setDefaultTimeout(WAIT);
        try {
            await answerAll(page, false);
            await page.goto(`${base}/league/`);
            await remember(page);
            await page.reload();
            if (label !== "This week") await openTab(page, label);
            // The page follows the tap a moment later (ui/after-paint.ts).
            await page.getByRole("heading", { level: 1, name: label }).waitFor();
            await page.locator(".otl-mside-name").nth(1).waitFor();
            const wrong = await page.evaluate((names) => {
                const [one, two] = document.querySelectorAll(".otl-mside-name");
                const points = [...document.querySelectorAll(".otl-mside-pts")];
                const problems = [];
                const lines = (el) =>
                    Math.round(
                        el.clientHeight / parseFloat(globalThis.getComputedStyle(el).lineHeight),
                    );
                const show = (mine, theirs) => {
                    one.textContent = mine;
                    two.textContent = theirs;
                    const [a, b] = points.map((el) => el.getBoundingClientRect().bottom);
                    if (Math.abs(a - b) > 1)
                        problems.push(`"${mine}" and "${theirs}": scores not on one line`);
                };
                for (const name of names) {
                    show(name, "Lambs");
                    if (one.scrollHeight > one.clientHeight + 1 || lines(one) > 2)
                        problems.push(`"${name}" is cut`);
                }
                show("Lambs", "W".repeat(40));
                if (lines(two) !== 2) problems.push("40 letters do not stop after two lines");
                const root = document.documentElement;
                if (root.scrollWidth > root.clientWidth) problems.push("40 letters widen the page");
                return problems;
            }, TEAM_NAMES);
            found.push(...wrong.map((what) => `${label}: ${what}`));
        } finally {
            await page.close();
        }
    }
    return found;
}

/** Lineup and Waivers use the screen: short on a phone, two columns from 900 px, with the
 * page's order (the keyboard's) the same as the order seen (a column at a time). */
async function layoutWorks(browser, base) {
    const found = [];
    const laptop = { viewport: { width: 1366, height: 768 } };
    for (const [device, settings, limit] of [
        ["390 x 844", PHONE, 2400],
        ["1366 x 768", laptop, 1400],
    ]) {
        for (const [tab, label] of [
            ["lineup", "Lineup"],
            ["waivers", "Waivers"],
        ]) {
            const page = await browser.newPage(settings);
            page.setDefaultTimeout(WAIT);
            try {
                await answerAll(page, false);
                await page.goto(`${base}/league/`);
                await remember(page);
                await page.reload();
                await openTab(page, label);
                await page
                    .locator(tab === "lineup" ? ".otl-lineup[data-wide]" : ".otl-wv")
                    .first()
                    .waitFor();
                const info = await page.evaluate((which) => {
                    const root = document.querySelector(
                        which === "lineup" ? ".otl-lineup[data-wide]" : ".otl-wv",
                    );
                    const cards = [
                        ...root.querySelectorAll(
                            ":scope > section, :scope > div > section, :scope > details, :scope > div > details",
                        ),
                    ].filter(
                        // Only a card with something to tab to has a keyboard order. The Waivers
                        // roster comes last in the page on purpose, though it fills the space
                        // under the moves on a wide screen.
                        (el) =>
                            el.closest(".otl-wv-roster") === null &&
                            el.getBoundingClientRect().height > 0 &&
                            el.querySelector(
                                "a[href], button, input, select, summary, [tabindex]",
                            ) !== null,
                    );
                    const rect = (el) => el.getBoundingClientRect();
                    // A full-width card ends a block: inside a block the order seen is a column
                    // at a time, and the blocks follow each other.
                    const wide = (el) => rect(el).width > rect(root).width * 0.7;
                    const seen = [];
                    let block = [];
                    const flush = () => {
                        block.sort(
                            (a, b) =>
                                Math.round(rect(a).left / 100) - Math.round(rect(b).left / 100) ||
                                rect(a).top - rect(b).top,
                        );
                        seen.push(...block);
                        block = [];
                    };
                    for (const el of cards) {
                        if (wide(el)) {
                            flush();
                            seen.push(el);
                        } else block.push(el);
                    }
                    flush();
                    const change = root.querySelector(".otl-swap");
                    return {
                        height: rect(root).height,

                        sameOrder: cards.every((el, i) => el === seen[i]),
                        changeBottom: change === null ? null : rect(change).bottom,
                        sideways:
                            document.documentElement.scrollWidth >
                            document.documentElement.clientWidth,
                    };
                }, tab);
                if (tab === "lineup" && info.height > limit)
                    found.push(
                        `${label} at ${device} is ${Math.round(info.height)} px (limit ${limit})`,
                    );
                if (!info.sameOrder)
                    found.push(`${label} at ${device}: the order read is not the order seen`);
                if (info.sideways) found.push(`${label} at ${device} scrolls sideways`);
                if (
                    tab === "lineup" &&
                    device.startsWith("390") &&
                    info.changeBottom !== null &&
                    info.changeBottom > 844
                )
                    found.push(
                        `${label} at ${device}: the first change is not fully on the first screen (${Math.round(info.changeBottom)} px)`,
                    );
            } finally {
                await page.close();
            }
        }
    }
    return found;
}

/** Opens a League page by its name: straight from the buttons, or through "More". */
async function openTab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("button", { name: label, exact: true }).click();
}

/** What opens the list of leagues: "Switch league", or on a phone the league's name in the
 * header. */
const switchLeague = (page) =>
    page.locator('[aria-controls="otl-chooser"]').filter({ visible: true }).first();

/** The league bar shows whole (#937: another tab's `.otl-bar` rule cut it to 10 px, and a
 * click on the clipped button still worked, so only the sizes can tell). */
async function leagueBarShowsWhole(page) {
    const bar = page.locator("section.otl-bar");
    await bar.waitFor({ state: "attached" });
    const { client, scroll } = await bar.evaluate((el) => ({
        client: el.clientHeight,
        // The way back to All leagues is taller than its line on purpose: it hangs out of it.
        scroll:
            el.scrollHeight +
            Math.min(
                0,
                ...[...el.querySelectorAll(":scope > .otl-back")].map((back) =>
                    Number.parseFloat(globalThis.getComputedStyle(back).marginBottom),
                ),
            ),
    }));
    // Its text may round to a pixel more than its box. On an upright phone the title is only
    // heard (issue #1689): the bar takes no room, or is a line of its own.
    const empty = client === 0 && (page.viewportSize()?.width ?? 0) <= 640;
    if (!empty && (client < scroll - 1 || client < 18))
        throw new Error(`the league bar is cut: ${client} px shown of ${scroll}`);
    const button = await switchLeague(page).boundingBox();
    if (button === null || button.height < 40) throw new Error("Switch league is cut");
}

/** Both sides' rosters: what the phone leaves closed is opened from its card. */
async function openRosters(page) {
    await page.getByRole("button", { name: "Find a trade", exact: true }).waitFor();
    const add = page.getByRole("button", { name: /^Add a player/ });
    while ((await add.count()) > 0) await add.first().click();
}

/** On a phone the trade analyzer has no box that scrolls inside the page, and "Analyze
 * trade" is in view with what is picked once each side has a player (#946). */
async function phoneTradeFits(page) {
    const boxes = await page
        .locator(".otl-trade-players")
        .evaluateAll((lists) => lists.map((el) => [el.clientHeight, el.scrollHeight]));
    for (const [client, scroll] of boxes)
        if (client < scroll)
            throw new Error(`a player list scrolls inside: ${client} of ${scroll}`);
    const bar = await page.locator(".otl-analyze-bar").boundingBox();
    const height = page.viewportSize()?.height ?? 0;
    if (bar === null || bar.y + bar.height > height + 1 || bar.y < 0)
        throw new Error("the Analyze trade bar is not in view");
    // In view is not enough: the app bar at the foot of the screen is drawn over the page.
    const covered = await page.getByRole("button", { name: "Analyze trade" }).evaluate((button) => {
        const box = button.getBoundingClientRect();
        const over = document.elementFromPoint(box.x + box.width / 2, box.bottom - 4);
        return button.contains(over) ? null : (over?.closest("nav")?.className ?? "something");
    });
    if (covered !== null) throw new Error(`Analyze trade is under ${covered}`);
    await page.getByText(/^You give .*, get /).waitFor();
}

/** A platform picked in the chooser the league bar opens. */
async function switchTo(page, platform) {
    await leagueBarShowsWhole(page);
    await switchLeague(page).click();
    await leagueBarShowsWhole(page);
    // The sites are behind "Add a league", under the list of the person's leagues.
    await page.getByRole("button", { name: "Add a league" }).click();
    await page.getByRole("button", { name: platform, exact: true }).click();
}

/** The list of leagues stays open over the page until a league is picked or it is closed. */
async function closeList(page) {
    await page.keyboard.press("Escape");
    await page.locator(".otl-sheet").waitFor({ state: "detached" });
}

/** One line of the page's large figure, which is larger on a computer. */
const oneLine = (device) => (device.viewport.width >= 1200 ? 100 : 60);

/** The Playoff odds page on a phone: the chance is on screen at once and the
 * table opens on the newest week, not the oldest. */
async function oddsProblems(page, device, extremes) {
    const out = [];
    const width = device.viewport.width;
    const now = page.locator(".otl-now");
    if ((await now.count()) !== 1) return ["odds: your own chance is not stated at the top"];
    const box = await now.boundingBox();
    // The extreme league name (about 100 W's) fills many lines above the card: only an
    // ordinary league must show the chance on the first screen.
    if (!extremes && width <= 420 && (box === null || box.y + box.height > 664))
        out.push(
            "odds: the chance and its sentence are not on screen without scrolling at 390 x 664",
        );
    const atEnd = (locator) =>
        locator.evaluate((el) => el.scrollWidth - el.clientWidth - el.scrollLeft <= 1);
    await page.getByText("Show as a table").click();
    await page.waitForTimeout(100);
    if (!(await atEnd(page.locator(".otl-scroll"))))
        out.push("odds: the table does not open on the newest week");
    const shown = (await now.locator(".otl-now-num").textContent())
        ?.trim()
        .replace("over 99%", ">99%")
        .replace("under 1%", "<1%");
    const numBox = await now.locator(".otl-now-num").boundingBox();
    if (numBox && numBox.height > oneLine(device))
        out.push("odds: the big number breaks across lines");
    const last = await page
        .locator(".otl-odds-table tbody tr")
        .evaluateAll((rows) => rows.map((r) => [r.textContent, r.lastElementChild?.textContent]));
    if (!last.some(([, cell]) => cell?.trim() === shown))
        out.push(`odds: the number ${shown} is not the last value in the table`);
    return out;
}

/** The Playoff odds page once the playoffs have started: the chance at the title and its
 * sentence are on a phone's first screen, with the teams still in under them. */
async function playoffsProblems(page, device, extremes) {
    const out = [];
    const now = page.locator(".otl-now");
    if ((await now.count()) !== 1)
        return ["odds playoffs: your own chance is not stated at the top"];
    const box = await now.boundingBox();
    // An extreme league name fills many lines above the card: only an ordinary one must
    // show the chance on the first screen.
    if (!extremes && device.viewport.width <= 420 && (box === null || box.y + box.height > 664))
        out.push("odds playoffs: the chance is not on screen without scrolling at 390 x 664");
    const numBox = await now.locator(".otl-now-num").boundingBox();
    if (numBox === null || numBox.height > oneLine(device))
        out.push("odds playoffs: the big number breaks across lines");
    if (!(await now.textContent())?.includes("to win the title, from the semifinals"))
        out.push("odds playoffs: the big number does not say it is the title chance");
    const shown = await page.locator(".otl-br-round:not(.ot-sr)").count();
    if (shown !== (device.viewport.width < 900 ? 1 : 3))
        out.push(`odds playoffs: ${shown} bracket rounds are drawn`);
    if (
        !(await page
            .locator(".otl-br-round:not(.ot-sr) .otl-br-game[data-mine] .otl-br-you")
            .count())
    )
        out.push("odds playoffs: your game is not marked on the bracket");
    if ((await page.locator(".otl-bk-row").count()) !== 4)
        out.push("odds playoffs: the teams still in are not listed");
    if (!(await page.locator(".otl-bk-out").textContent())?.includes("out in the quarterfinals"))
        out.push("odds playoffs: the teams out are not listed");
    return out;
}

/** On a laptop with nothing to change, the line that says so runs across and the best lineup
 * starts at the left edge under it: no column left empty. */
async function calmLineup(page, settings) {
    if (settings.viewport.width < 900) return [];
    const [line, best] = await Promise.all(
        [".otl-fine", ".otl-lineup-right"].map((at) => page.locator(at).boundingBox()),
    );
    return Math.abs(line.x - best.x) < 2 && best.y > line.y && line.width > best.width
        ? []
        : ["the best lineup doesn't start under the line that says the lineup is fine"];
}

/** Off-season rows on a laptop have room for their words. */
async function offSeasonRows(page) {
    const narrow = await page
        .locator(".otl-off .otl-menu-text")
        .evaluateAll((els) => els.filter((el) => el.getBoundingClientRect().width < 150).length);
    return narrow === 0 ? [] : [`${narrow} off-season rows squeeze their words`];
}

/** A finished league: its first tab, its recap, and its card among all your leagues. */
function finishedScreens(extremes) {
    const more = extremes ? "-extremes" : "";
    const shared = {
        path: "/league/",
        extremes,
        state: {
            guillotine: false,
            name: "Office",
            status: "complete",
            draftId: "9001",
            hasPlayers: true,
        },
    };
    const over = (page) =>
        page.route("**/playoff-odds**", (route) => json(route, playoffOddsOver(extremes)));
    const first = async (page) => {
        await over(page);
        await page.reload();
        await page.getByText("Out in the semifinals").waitFor();
        await page.getByRole("button", { name: "Off-season", exact: true }).waitFor();
    };
    return [
        { ...shared, name: `league-off-season${more}`, act: first, verify: offSeasonRows },
        {
            ...shared,
            name: `league-recap-over${more}`,
            act: async (page) => {
                await first(page);
                await page.getByRole("button", { name: "See the season recap" }).click();
                await page.getByRole("heading", { name: /^Your (season|awards)$/ }).waitFor();
            },
        },
        {
            ...shared,
            name: `leagues-over${more}`,
            act: async (page) => {
                await over(page);
                const ended = userLeagues(extremes).map((one) => ({ ...one, status: "complete" }));
                await page.route("**/sleeper/users/**", (route) => json(route, ended));
                await page.evaluate(() =>
                    globalThis.localStorage.setItem(
                        "ontheclock.league.count.v1",
                        JSON.stringify({ n: 2, at: Date.now() }),
                    ),
                );
                await page.reload();
                await page.getByText("Out in the semifinals").nth(1).waitFor();
            },
        },
    ];
}

/** A name typed for "You get" finds its man on other teams too, and one tap takes him and
 * his team (#1608). Leaves nobody chosen. */
async function searchTheLeague(page) {
    const get = page.locator(".otl-trade-team").nth(1);
    const team = get.getByRole("combobox");
    const before = await team.inputValue();
    await get.getByRole("searchbox").fill("an");
    await get.getByRole("heading", { name: "On other teams" }).waitFor();
    if (SHOTS !== null) {
        await get.screenshot({
            path: join(SHOTS, `trade-search-${page.viewportSize()?.width}.png`),
        });
    }
    await get.locator(".otl-others + ul input").first().click();
    if ((await team.inputValue()) === before) throw new Error("the team did not follow");
    await get.locator(".otl-trade-players input:checked").uncheck();
}

/** The screens: a page, what to do on it, and what shows it has its data. */
/** Managers, Power rankings and Trades and pickups keep part of a row, or their charts, behind
 * a tap: opened, it has to fit as well. */
async function openRow(page, id) {
    if (id === "weeks-ahead") {
        await page.locator(".otl-wk-press").first().click();
        await page.locator(".otl-wk-seats li").first().waitFor();
    }
    if (id === "power") {
        const said = page.locator(".otl-power-blurb");
        const before = await said.count();
        await page.locator(".otl-power-open").last().click();
        check((await said.count()) === before + 1, "a tap on a team opens its sentence");
    }
    const phone = (page.viewportSize()?.width ?? 1000) < 700;
    if (id === "managers" && phone) {
        await page
            .getByRole("button", { name: /^More about / })
            .first()
            .click();
        await page.locator(".otl-mgr-fold").waitFor();
    }
    if (id === "moves" && phone) {
        await page.getByText("Charts: every team, week by week").click();
        await page.getByRole("heading", { name: "Net points from moves, by team" }).waitFor();
    }
}

/** The pages the four buttons open: they leave keyboard focus on the button. */
const BUTTON_TABS = new Set(["week", "lineup", "waivers", "trade"]);

/** Every page names its own heading (`data-page-heading`, issue #1204), and a page opened
 * from the More list has taken keyboard focus there: not on the body, not on a card below. */
async function landsOnHeading(page, id) {
    await page.locator("[data-page-heading]").first().waitFor({ state: "attached" });
    if (BUTTON_TABS.has(id)) return;
    await page
        .waitForFunction(() => document.activeElement?.matches("[data-page-heading]"), null, {
            timeout: 5000,
        })
        .catch(() => {
            throw new Error(`${id}: keyboard focus is not on the page's heading`);
        });
}

function screens() {
    const list = [];
    // Two teams side by side has no row under More: it is opened by its address.
    for (const extremes of [false, true])
        list.push({
            name: `league-two-teams${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.evaluate(() => (globalThis.location.hash = "#two-teams"));
                await page.getByRole("rowheader", { name: /Playoff chance/ }).waitFor();
            },
        });
    for (const extremes of [false, true])
        for (const [id, label, shown] of TABS)
            list.push({
                name: `league-${id}${extremes ? "-extremes" : ""}`,
                path: "/league/",
                extremes,
                verify:
                    id === "odds" ? (page, device) => oddsProblems(page, device, extremes) : null,
                act: async (page) => {
                    await openTab(page, label);
                    await landsOnHeading(page, id);
                    if (id === "rivalries") {
                        // One rival opened: the screen then holds their games too.
                        await page.locator(".otv-open").first().click();
                        await page.getByRole("list", { name: "Every game" }).waitFor();
                    }
                    if (id === "trade") {
                        // One tap from the top to the analyzer, then one player from each
                        // side, then the analysis.
                        // The check is what opens, with your roster (both on a laptop).
                        await openRosters(page);
                        const phone = (page.viewportSize()?.width ?? 1000) <= 640;
                        await searchTheLeague(page);
                        for (const team of await page.locator(".otl-trade-team").all()) {
                            await team
                                .locator(".otl-trade-players input[type=checkbox]")
                                .first()
                                .check();
                            // The last player of a long list can be reached under the bar.
                            await team
                                .locator(".otl-trade-players input[type=checkbox]")
                                .last()
                                .check();
                            await team
                                .locator(".otl-trade-players input[type=checkbox]")
                                .last()
                                .uncheck();
                        }
                        if (phone) await phoneTradeFits(page);
                        await page.getByRole("button", { name: "Analyze trade" }).click();
                        await page.getByRole("heading", { name: shown }).waitFor();
                        await page
                            .getByText(/^(Better|Worse|About even) for you$/)
                            .first()
                            .waitFor();
                        // A suggested trade fills both sides of the analyzer.
                        await page
                            .getByRole("button", { name: "Find a trade", exact: true })
                            .click();
                        // One tap on an idea answers it.
                        await page
                            .getByRole("button", { name: /^Check this trade/ })
                            .first()
                            .click();
                        await page.getByRole("heading", { name: shown }).waitFor();
                    } else if (id === "waivers") {
                        // A remembered league is one bar; the chooser opens on request.
                        await leagueBarShowsWhole(page);
                        await switchLeague(page).click();
                        await leagueBarShowsWhole(page);
                        await page.getByRole("button", { name: "Add a league" }).click();
                        await page.getByText("Use a league link instead").click();
                        await page.getByLabel("Sleeper league link or number").fill(LEAGUE);
                        await page.getByLabel("Your Sleeper username").fill("someone");
                        await page.getByRole("button", { name: "Use this league" }).click();
                        await page.getByRole("heading", { name: /waiver moves/ }).waitFor();
                    } else {
                        await page.locator(".ots-frame h2").first().waitFor();
                        if (id === "odds")
                            await page.locator(".otl-now, .otl-now-none").first().waitFor();
                        if (shown !== null)
                            await page.getByRole("heading", { name: shown }).waitFor();
                        await openRow(page, id);
                    }
                },
            });
    list.push(...finishedScreens(false), ...finishedScreens(true));
    // Week recap with every game's two lineups and benches open (#2044): nothing is read
    // for them, and they fit a phone.
    for (const extremes of [false, true])
        list.push({
            name: `league-week-recap-lineups${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            verify: null,
            act: async (page) => {
                await openTab(page, "Week recap");
                await page.getByRole("heading", { name: "Awards" }).waitFor();
                const asked = [];
                // Not the recap's own late read of score corrections, which may land here.
                page.on("request", (r) => {
                    const url = r.url();
                    if (url.includes("/api/v1/") && !url.includes("/api/v1/corrections/"))
                        asked.push(url);
                });
                const shut = page.locator('.otw-open[aria-expanded="false"]');
                while ((await shut.count()) > 0) await shut.first().click();
                const games = await page.locator(".otw-open").count();
                await page
                    .locator(".otw-past")
                    .nth(games - 1)
                    .waitFor();
                for (const bench of await page.locator(".otw-past summary").all())
                    await bench.click();
                if (asked.length > 0) throw new Error(`opening lineups asked for ${asked[0]}`);
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-odds-playoffs${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            verify: (page, device) => playoffsProblems(page, device, extremes),
            act: async (page) => {
                await page.route("**/playoff-odds**", (route) =>
                    json(route, playoffOddsInPlayoffs(extremes)),
                );
                await openTab(page, "Playoff odds");
                await page.locator(".otl-bk").waitFor();
            },
        });
    // A link to a league that isn't there any more (#1549), and one that Sleeper can't read.
    for (const [name, status] of [
        ["league-gone", 404],
        ["league-site-down", 503],
    ])
        list.push({
            name,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/leagues/1180208371531350099/**", (route) =>
                    json(route, { detail: "Sleeper is unavailable" }, status),
                );
                await page.locator(".otl-tabs").waitFor();
                await page.evaluate(() => {
                    globalThis.location.hash = "#lineup/sleeper/1180208371531350099/someone";
                });
                const said = { 404: "This league isn't here any more", 503: "Sleeper isn't" };
                await page.getByText(said[status]).waitFor();
            },
        });
    // "Try again" by keyboard: the button goes away, and the person ends on the page's heading.
    list.push({
        name: "league-try-again",
        path: "/league/",
        extremes: false,
        act: async (page) => {
            let down = true;
            await page.route("**/waivers**", (route) =>
                down ? json(route, { detail: "Sleeper is down" }, 500) : route.fallback(),
            );
            await openTab(page, "Waivers");
            // The page follows the tap a moment later (ui/after-paint.ts): not This week's button.
            await page.getByRole("heading", { level: 1, name: "Waivers" }).waitFor();
            const again = page.getByRole("button", { name: "Try again" });
            await again.waitFor();
            down = false;
            await again.press("Enter");
            await page.waitForFunction(
                () => document.activeElement?.id === "otl-moves-title",
                null,
                { timeout: 5000 },
            );
        },
    });
    // Every league of both sites in one list (#1472).
    for (const extremes of [false, true])
        list.push({
            name: `league-switch-list${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.route("**/espn/leagues", (route) =>
                    json(
                        route,
                        ["1754690", "1754691"].map((leagueId, i) => ({
                            leagueId,
                            season: 2026,
                            teams: 10,
                            readAt: new Date(Date.now() - 9 * i * 24 * 3600 * 1000).toISOString(),
                            drafted: true,
                            seasonOver: false,
                        })),
                    ),
                );
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await switchLeague(page).click();
                await page.getByRole("list", { name: "Your leagues" }).waitFor();
                await page.getByRole("button", { name: "Add a league" }).waitFor();
                await leagueBarShowsWhole(page);
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-switch${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await switchLeague(page).click();
                await leagueBarShowsWhole(page);
                await page.getByRole("button", { name: "Add a league" }).click();
                await page.getByLabel("Your Sleeper username").fill("someone");
                await page.getByRole("button", { name: "Find my leagues" }).click();
                await page.getByRole("list", { name: "Your Sleeper leagues" }).waitFor();
                await leagueBarShowsWhole(page);
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-trade-offers${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.route("**/trade-ideas", (route) =>
                    json(route, tradeIdeasWithOffers(extremes)),
                );
                await openTab(page, "Trades");
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                await page.getByRole("heading", { name: "Your offers" }).waitFor();
                await page.getByRole("button", { name: "They accepted" }).waitFor();
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-trade-named${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.route("**/trade-ideas", (route) =>
                    route.request().postData()?.includes('"get"')
                        ? json(route, tradeIdeasNamed(extremes))
                        : json(route, tradeIdeas(extremes)),
                );
                await openTab(page, "Trades");
                // (The button stands under a chosen player, so he is chosen first.)
                await openRosters(page);
                const theirs = page
                    .locator(".otl-trade-team")
                    .nth(1)
                    .locator("input[type=checkbox]");
                // Six players are never all kickers and defenses, who have no button.
                for (let k = 0; k < 6; k += 1) await theirs.nth(k).check();
                await page
                    .locator(".otl-trade-team")
                    .nth(1)
                    .getByRole("button", { name: "Done", exact: true })
                    .click();
                await page
                    .getByRole("button", { name: /^Find offers for him/ })
                    .first()
                    .click();
                await page.getByRole("heading", { name: /^Offers for / }).waitFor();
                await page.getByRole("button", { name: "Back to the usual ideas" }).waitFor();
            },
        });
    list.push({
        name: "league-trade-offers-ideas-hidden",
        path: "/league/",
        extremes: false,
        act: async (page) => {
            // A league that keeps players gets no ideas, and the person's offers are read alone.
            await page.route("**/trade-league**", (route) =>
                json(route, { ...tradeLeague(), keepsPlayers: true }),
            );
            await page.route("**/trade-offers**", (route) =>
                json(route, tradeIdeasWithOffers().offers),
            );
            await openTab(page, "Trades");
            await page.getByRole("heading", { name: "Your offers" }).waitFor();
            await page.getByRole("button", { name: "They accepted" }).waitFor();
        },
    });
    for (const [state, status, body, text] of [
        ["empty", 200, { ...tradeIdeas(), ideas: [] }, "No trade looks worth offering this week."],
        ["too-slow", 503, { detail: "slow" }, "couldn't look for trades"],
    ])
        list.push({
            name: `league-trade-ideas-${state}`,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/trade-ideas", (route) => json(route, body, status));
                await openTab(page, "Trades");
                // The ideas are behind the switch, and are asked for once it is opened.
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                await page.getByText(text).waitFor();
            },
        });
    for (const [state, ideas, text] of [
        ["", tradeIdeas(), "On ESPN leagues this was only tested on made-up leagues."],
        ["-empty", { ...tradeIdeas(), ideas: [] }, "No trade looks worth offering this week."],
        [
            "-no-scoring",
            {
                ...tradeIdeas(),
                ideas: [],
                unavailable: "Open your league on ESPN with the newest extension first.",
            },
            "Open your league on ESPN with the newest extension first.",
        ],
    ])
        list.push({
            name: `league-trade-ideas-espn${state}`,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/api/v1/espn/leagues**", (route) => {
                    const path = new URL(route.request().url()).pathname;
                    if (path.endsWith("/trade-league")) return json(route, tradeLeague());
                    if (path.endsWith("/trade-ideas")) return json(route, ideas);
                    if (path.endsWith("/trade-analysis")) return json(route, tradeAnalysis(false));
                    return json(route, [
                        { leagueId: "111", season: 2026, readAt: "2026-12-15T00:00:00Z" },
                    ]);
                });
                await switchTo(page, "ESPN");
                await closeList(page);
                await openTab(page, "Trades");
                await page.getByRole("button", { name: "Find a trade", exact: true }).click();
                // How far to trust the ideas is folded under them.
                if (state === "") await page.getByText("How good are these ideas?").click();
                await page.getByText(text).first().waitFor();
            },
        });
    // An ESPN league read 9 days ago, before its draft (issue #997): the bar and the
    // chooser both say how old the read is, and the advice tab explains instead of
    // showing a stale lineup.
    list.push({
        name: "league-espn-read-9-days-old",
        path: "/league/",
        extremes: false,
        act: async (page) => {
            const readAt = new Date(Date.now() - 9 * 24 * 3600 * 1000).toISOString();
            await page.route("**/api/v1/espn/leagues**", (route) => {
                const path = new URL(route.request().url()).pathname;
                if (path.endsWith("/api/v1/espn/leagues"))
                    return json(route, [{ leagueId: "111", season: 2027, readAt }]);
                return json(route, { detail: "last read before its draft" }, 409);
            });
            await switchTo(page, "ESPN");
            await page
                .getByText(/Last read on ESPN 9 days ago/)
                .first()
                .waitFor();
            // The chooser stays open over the page, but its list can come after the line.
            const chooser = page.getByRole("list", { name: "Your ESPN leagues" });
            await chooser.waitFor();
        },
        verify: async (page) => {
            const lines = await page.getByText(/Last read on ESPN 9 days ago/).count();
            return lines === 2
                ? []
                : [`expected the age in the bar and the chooser, found ${lines}`];
        },
    });
    // The same league on day 9 on the Scouting page (its report, with its age) and the
    // Practice page (still listed: its copy lives two weeks).
    list.push({
        name: "scouting-espn-read-9-days-old",
        path: "/scouting/",
        extremes: false,
        act: async (page) => {
            const readAt = new Date(Date.now() - 9 * 24 * 3600 * 1000).toISOString();
            const report = JSON.parse(
                readFileSync(join(root, "tests/fixtures/scouting-report.json"), "utf8"),
            );
            await page.route("**/api/v1/espn/leagues**", (route) =>
                json(
                    route,
                    new URL(route.request().url()).pathname.endsWith("/api/v1/espn/leagues")
                        ? [{ leagueId: "111", season: 2027, readAt }]
                        : { ...report, platform: "espn", readAt },
                ),
            );
            // The League page's choice is what Scouting's bar reads (an ESPN league: its id).
            await page.evaluate(() => {
                globalThis.localStorage.setItem("ontheclock.league.platform.v1", "espn");
                globalThis.localStorage.setItem("ontheclock.league.espn.v1", "111");
                // The first visit may have saved "Your league" as the Sleeper one by now. The
                // League page moves that record along with its choice; here it goes.
                globalThis.localStorage.removeItem("ontheclock.setup.v1");
            });
            await page.reload();
            await page
                .getByText(/9 days old/)
                .first()
                .waitFor();
        },
    });
    list.push({
        name: "practice-espn-league-day-9",
        path: "/practice/",
        extremes: false,
        act: async (page) => {
            await page.route("**/api/v1/practice/espn-leagues", (route) =>
                json(route, [
                    {
                        leagueId: "111",
                        name: "Office League",
                        teams: 12,
                        draftType: "snake",
                        yourTeam: null,
                    },
                ]),
            );
            // Without the practice draft `remember` saved, the page opens on its setup.
            await page.evaluate(() => {
                globalThis.localStorage.removeItem("ontheclock.practice.v1");
                // "Your league" follows the League page's choice: this ESPN league.
                globalThis.localStorage.setItem("ontheclock.league.platform.v1", "espn");
                globalThis.localStorage.setItem("ontheclock.league.espn.v1", "111");
            });
            await page.reload();
            await page
                .getByText(/Office League/)
                .first()
                .waitFor({ state: "attached" });
        },
    });
    for (const extremes of [false, true])
        list.push({
            name: `league-lineup-fine${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            fine: true,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await page.getByText("Your lineup is fine").waitFor();
            },
            verify: extremes ? undefined : calmLineup,
        });
    // The final is over: the title fills the score card, second place does not.
    for (const [name, points, words] of [
        ["title", 128.4, "You won the title."],
        ["second", 104.8, "You finished second."],
    ])
        for (const tab of ["This week", "Lineup"])
            list.push({
                name: `league-${name}-${tab === "Lineup" ? "lineup" : "week"}`,
                path: "/league/",
                act: async (page) => {
                    await page.route("**/lineup?*", (route) => json(route, wonFinal(points)));
                    await page.reload();
                    await page.getByRole("button", { name: tab, exact: true }).click();
                    await page.getByText(words).waitFor();
                },
            });
    for (const extremes of [false, true])
        list.push({
            name: `league-both-lineups${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await page.getByRole("button", { name: "See both lineups" }).click();
                await page.getByRole("table", { name: "Starters" }).waitFor();
                await page.getByText("Both benches").click();
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `league-lineup-guillotine${extremes ? "-extremes" : ""}`,
            path: "/league/",
            extremes,
            guillotine: true,
            act: async (page) => {
                await page.getByRole("button", { name: "Lineup", exact: true }).click();
                await page.getByRole("heading", { name: "Who could go out" }).waitFor();
            },
        });
    // A guillotine league's own pages: the week, the race on one page, and how it ended.
    for (const extremes of [false, true])
        for (const [name, tab, text, guillotine] of [
            ["week-guillotine", "This week", /to survive this week/, true],
            ["whos-left", "Who's left", "4 teams still in", true],
            ["trades-guillotine", "Trades", /suggest trades in guillotine/, true],
            ["week-knocked-out", "This week", "Knocked out in week 8", "out"],
            ["lineup-knocked-out", "Lineup", /week 8/, "out"],
            ["waivers-knocked-out", "Waivers", "The teams still in", "out"],
        ])
            list.push({
                name: `league-${name}${extremes ? "-extremes" : ""}`,
                path: "/league/",
                extremes,
                guillotine,
                act: async (page) => {
                    await openTab(page, tab);
                    await page.getByText(text).first().waitFor();
                },
            });
    // The hosting is off: its own 404 (and a 502 page) on every call. No page may blame the
    // league, the Sleeper name or ESPN; each says the server is switched off.
    for (const [tab, platform, host] of [
        ["Lineup", "Sleeper", "404"],
        ["Power rankings", "Sleeper", "404"],
        ["Playoff odds", "Sleeper", "502"],
        ["Lineup", "ESPN", "404"],
    ])
        list.push({
            name: `league-server-off-${tab.toLowerCase().replace(" ", "-")}-${platform.toLowerCase()}-${host}`,
            path: "/league/",
            extremes: false,
            act: async (page) => {
                await page.route("**/api/v1/**", (route) =>
                    host === "404"
                        ? route.fulfill({
                              status: 404,
                              contentType: "application/json",
                              headers: { "x-railway-fallback": "true" },
                              body: JSON.stringify({
                                  status: "error",
                                  code: 404,
                                  message: "Application not found",
                              }),
                          })
                        : route.fulfill({
                              status: 502,
                              contentType: "text/html",
                              body: "<html><body>Bad Gateway</body></html>",
                          }),
                );
                if (platform === "ESPN") {
                    await switchTo(page, "ESPN");
                    await closeList(page);
                }
                await openTab(page, tab);
                await page.getByText("switched off or restarting").first().waitFor();
            },
            verify: async (page) => {
                const text = await page.locator("body").innerText();
                return [
                    "wasn't found",
                    "Open the league on ESPN",
                    "No ESPN read",
                    "No Sleeper user",
                    "No season history from ESPN",
                ]
                    .filter((wrong) => text.includes(wrong))
                    .map((wrong) => `the page says "${wrong}" when the server is off`);
            },
        });
    for (const extremes of [false, true])
        list.push({
            name: `keepers${extremes ? "-extremes" : ""}`,
            path: "/keepers/",
            extremes,
            act: async (page) => {
                await page
                    .getByText(/^(Use another league or username|Read my keepers from Sleeper)$/)
                    .click();
                await page.getByLabel("League link or id").fill(LEAGUE);
                await page.getByLabel("Your Sleeper username").fill("someone");
                await page.getByRole("button", { name: "Read my league" }).click();
                await page.getByRole("button", { name: "Compare my keepers" }).click();
                await page.locator(".ots-frame h2").nth(1).waitFor();
                await page.waitForTimeout(150);
            },
        });
    // A league that hasn't drafted (#954, #1424): the first tab is its draft, the others say
    // when they open and lead there in one tap.
    for (const [id, label, opens] of [
        ["lineup", "Lineup", "Your lineup opens after your draft"],
        ["waivers", "Waivers", "Waivers open after your draft"],
        ["trade", "Trades", "Trades open after your draft"],
    ])
        for (const [kind, status, title] of [
            ["pre", "pre_draft", opens],
            ["on", "drafting", opens],
            ["over", "complete", "This season is over"],
        ])
            list.push({
                name: `league-${id}-${kind}-draft`,
                path: "/league/",
                extremes: false,
                state: {
                    guillotine: false,
                    name: "Office",
                    status,
                    draftId: "9001",
                    hasPlayers: false,
                },
                act: async (page) => {
                    await openTab(page, label);
                    await page.getByRole("heading", { name: title }).waitFor();
                    if (status !== "complete") {
                        await page.getByRole("button", { name: "Go to your draft" }).click();
                        const link = page.getByRole("link", { name: "Follow this league's draft" });
                        check(
                            (await link.getAttribute("href")) === "/app/?draft=9001",
                            "follow link",
                        );
                        await openTab(page, label);
                        await page.getByRole("heading", { name: title }).waitFor();
                    }
                    check((await page.getByRole("alert").count()) === 0, `${id} ${kind}: no alert`);
                    check(
                        (await page.getByRole("button", { name: "Try again" }).count()) === 0,
                        `${id} ${kind}: no Try again`,
                    );
                },
            });
    list.push({
        name: "practice",
        path: "/practice/",
        extremes: false,
        act: (page) => page.getByRole("list", { name: "Players left" }).waitFor(),
    });
    for (const path of ["/stats/", "/strategies/"])
        list.push({
            name: path.replaceAll("/", ""),
            path,
            extremes: false,
            act: (page) => page.locator(".ots-frame h2").first().waitFor(),
        });
    return list;
}

/** A Lineup page left open on a phone that sleeps for an hour (#1001): back on the page it
 * reads again by itself, and a starter ruled out meanwhile is under "Fix first" ("Do now" on
 * a phone) with no tap. */
async function wakeReadsAgain(browser, base) {
    const page = await browser.newPage(PHONE);
    page.setDefaultTimeout(WAIT);
    try {
        await page.clock.install({ time: new Date("2026-12-27T15:50:00Z") });
        await answerAll(page, false);
        let reads = 0;
        let ruledOut = false;
        await page.route("**/sleeper/leagues/*/lineup*", (route) => {
            reads += 1;
            // The lineup as it was at 9:50 AM, then the one with the starter ruled out.
            return json(route, lineupAdvice(false, false, !ruledOut));
        });
        await page.goto(`${base}/league/`);
        await remember(page);
        await openTab(page, "Lineup");
        await page.getByRole("heading", { name: "Best lineup" }).waitFor();
        check(
            (await page.getByRole("heading", { name: FIX_CARD }).count()) === 0,
            "at 9:50 nobody needs fixing",
        );
        const setVisibility = (state) =>
            page.evaluate((value) => {
                Object.defineProperty(document, "visibilityState", {
                    configurable: true,
                    get: () => value,
                });
                document.dispatchEvent(new Event("visibilitychange"));
            }, state);
        // The page opened on This week, which read the lineup too; count from here, once
        // nothing asked for so far is still on its way.
        await page.waitForLoadState("networkidle");
        const before = reads;
        await setVisibility("hidden");
        ruledOut = true;
        await page.clock.fastForward("01:05:00");
        check(reads === before, "a hidden Lineup page sends no request");
        await setVisibility("visible");
        await page.getByRole("heading", { name: FIX_CARD }).waitFor();
        check(
            reads === before + 1,
            "waking after 65 minutes asks once, and the starter is among what to do",
        );
    } finally {
        await page.close();
    }
}

/** A starter ruled out while the page is open and scrolled to "Best lineup" (#1015): the
 * re-read says so in a line that is on screen, "Show me" brings what to fix into view with
 * focus on its heading, and the page still passes the accessibility checks with it showing. */
async function newLineShown(browser, base, device) {
    const settings = { ...device, viewport: { width: device.viewport.width, height: 664 } };
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT);
    try {
        await page.clock.install({ time: new Date("2026-12-27T15:50:00Z") });
        await answerAll(page, false);
        let ruledOut = false;
        await page.route("**/sleeper/leagues/*/lineup*", (route) =>
            json(route, lineupAdvice(false, false, !ruledOut)),
        );
        await page.goto(`${base}/league/`);
        await remember(page);
        await openTab(page, "Lineup");
        const best = page.getByRole("heading", { name: "Best lineup" });
        await best.waitFor();
        await best.scrollIntoViewIfNeeded();
        ruledOut = true;
        await page.clock.fastForward("05:05");
        const line = page.getByRole("status").filter({ hasText: "New since" });
        await line.waitFor();
        const inView = (locator) =>
            locator.evaluate((el) => {
                const box = el.getBoundingClientRect();
                return box.top >= -1 && box.bottom <= globalThis.innerHeight;
            });
        check(await inView(line), `${settings.viewport.width} px: the new line is on screen`);
        const sizes = await page
            .getByRole("button", { name: /Show me|Dismiss/ })
            .evaluateAll((els) => els.map((el) => el.getBoundingClientRect().height));
        check(
            sizes.every((h) => h >= 44),
            "Show me and Dismiss are at least 44 px high",
        );
        const problems = await pageProblems(page, null, settings);
        const layout = await layoutWorks(browser, base);
        check(
            layout.length === 0,
            `Lineup and Waivers are short on a phone, in two columns on a laptop, in reading order${layout.length ? `: ${layout.join("; ")}` : ""}`,
        );
        check(
            problems.length === 0,
            `the page with the line passes the checks: ${problems.join("; ")}`,
        );
        await page.getByRole("button", { name: "Show me" }).click();
        const fix = page.getByRole("heading", { name: FIX_CARD });
        // The scroll may be smooth: give it a moment, and say where the heading was if it fails.
        let where = null;
        for (let i = 0; i < 20 && !(await inView(fix)); i += 1) {
            await page.waitForTimeout(100);
            where = await fix.evaluate((el) => JSON.stringify(el.getBoundingClientRect()));
        }
        check(await inView(fix), `Show me brings what to fix into view ${where ?? ""}`);
        check(
            await fix.evaluate((el) => document.activeElement === el),
            "and puts the focus on its heading",
        );
        await page.getByRole("button", { name: "Dismiss" }).click();
        check((await page.getByText("New since").count()) === 0, "Dismiss removes the line");
    } finally {
        await page.close();
    }
}

/** Keyboard focus and the title (#1017): a page opened from More takes focus on its heading,
 * "Back to More" on More's, and a timed re-read moves nothing. The title follows the page. */
async function focusKept(browser, base) {
    const page = await browser.newPage(DESKTOP);
    page.setDefaultTimeout(WAIT);
    try {
        await page.clock.install({ time: new Date("2026-12-27T15:50:00Z") });
        await answerAll(page, false);
        await page.goto(`${base}/league/`);
        await remember(page);
        const titled = async (title, what) => {
            await page.waitForFunction((t) => document.title === t, title).catch(() => null);
            check((await page.title()) === title, what);
        };
        const onHeading = (name) =>
            page.evaluate(
                (wanted) =>
                    document.activeElement?.tagName === "H2" &&
                    document.activeElement.textContent.includes(wanted),
                name,
            );
        await page.getByRole("button", { name: "Lineup", exact: true }).click();
        await titled("Lineup · League · Handcuff", "the Lineup tab is titled Lineup");
        await page.getByRole("button", { name: "Waivers", exact: true }).click();
        await titled("Waivers · League · Handcuff", "the Waivers tab is titled Waivers");
        await page.getByRole("button", { name: "More", exact: true }).focus();
        await page.keyboard.press("Enter");
        await page.getByRole("heading", { name: "More", exact: true }).waitFor();
        check(
            await page.evaluate(() => document.activeElement?.textContent === "More"),
            "the More button keeps focus when the list opens",
        );
        await page.getByRole("button", { name: "Playoff odds", exact: true }).focus();
        await page.keyboard.press("Enter");
        await page.locator("#otl-odds-title").waitFor();
        await page.waitForFunction(() => document.activeElement?.id === "otl-odds-title");
        check(await onHeading("week by week"), "Playoff odds: focus is on the page's heading");
        await titled("Playoff odds · League · Handcuff", "the page is titled Playoff odds");
        const top = await page.evaluate(() => globalThis.scrollY);
        await page.clock.fastForward("05:05");
        check(
            (await page.evaluate(() => document.activeElement?.id)) === "otl-odds-title" &&
                (await page.evaluate(() => globalThis.scrollY)) === top,
            "a timed re-read moves neither focus nor the page",
        );
        await page.getByRole("button", { name: "Back to More" }).focus();
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => document.activeElement?.id === "otl-more-title");
        await titled("More · League · Handcuff", "the More list is titled More");
    } finally {
        await page.close();
    }
}

/** Best waiver and free-agent pickups (#2956): each row is one line, picture, words and
 * points from left to right, on a phone and a laptop, with one player and with two. */
async function pickupRows(browser, base) {
    const card = transactionsCard();
    const two = card.moves.find((move) => move.kind !== "trade");
    const side = two.sides[0];
    side.gets = [...side.gets, "Second Man"];
    side.getsPlayers = [
        ...side.getsPlayers,
        { ...side.getsPlayers[0], playerId: "9999", name: "Second Man" },
    ];
    two.swing = 999;
    const found = [];
    for (const [device, settings] of [
        ["phone", PHONE],
        ["laptop", { ...DESKTOP, viewport: { width: 1440, height: 900 } }],
    ]) {
        const page = await browser.newPage(settings);
        page.setDefaultTimeout(WAIT);
        try {
            await answerAll(page, false);
            await page.route("**/sleeper/leagues/*/transactions*", (route) => json(route, card));
            await page.goto(`${base}/league/`);
            await remember(page);
            await page.reload();
            await openTab(page, "Trades and pickups");
            await page.locator("li.otl-pickup").first().waitFor();
            const wrong = await page.evaluate(() =>
                [...document.querySelectorAll("li.otl-pickup")].flatMap((row, at) => {
                    const boxes = [...row.children].map((part) => part.getBoundingClientRect());
                    const inLine = boxes.every(
                        (box, i) =>
                            i === 0 ||
                            (box.left >= boxes[i - 1].right - 1 &&
                                box.top < boxes[0].bottom &&
                                box.bottom > boxes[0].top),
                    );
                    return boxes.length === 3 && inLine ? [] : [`pickup ${at} is not one line`];
                }),
            );
            found.push(...wrong.map((line) => `${device}: ${line}`));
        } finally {
            await page.close();
        }
    }
    return found;
}

/** Standings while a week is being played (#1982): a Sleeper league with one week of the
 * regular season left and six games on. Both views pass the screen checks, a row keeps its
 * height in both, and the switch keeps its place. */
async function weekPlaying(browser, base) {
    const card = transactionsCard();
    card.luck.weeks = card.luck.weeks.slice(0, -1);
    card.mine = 7;
    const side = (team, points) => ({
        ...{ teamId: String(team), name: `Team ${team}`, points },
        ...{ left: 2, chance: null, projected: null },
    });
    const games = [0, 1, 2, 3, 4, 5].map((n) => ({
        first: side(n + 1, 120 - n * 7),
        second: side(12 - n, 60 + n * 14),
    }));
    const around = { games, ranked: [], idle: [], asOf: null, before: false };
    // The fixture's lineup is a playoff week: this one is the regular season's last.
    const week = card.luck.weeks.length + 1;
    const lineup = { ...lineupAdvice(), playoffs: undefined, week, around };
    const found = [];
    for (const [device, settings] of DEVICES) {
        const page = await browser.newPage(settings);
        page.setDefaultTimeout(WAIT);
        try {
            await answerAll(page, false);
            await page.route("**/sleeper/leagues/*/lineup*", (route) => json(route, lineup));
            await page.route("**/sleeper/leagues/*/transactions*", (route) => json(route, card));
            await page.goto(`${base}/league/`);
            await remember(page);
            await page.reload();
            await openTab(page, "Standings");
            const group = page.getByRole("group", { name: "Which standings to show" });
            await group.waitFor();
            const measured = () =>
                page.evaluate(() => ({
                    rows: [...document.querySelectorAll(".otl-stand > li")]
                        .map((row) => Math.round(row.getBoundingClientRect().height))
                        .sort((a, b) => a - b)
                        .join(),
                    top: Math.round(
                        document.querySelector(".otl-stand-switch").getBoundingClientRect().top +
                            globalThis.scrollY,
                    ),
                }));
            const views = [];
            for (const [view, name] of [
                ["held", "If scores hold"],
                ["now", "Now"],
            ]) {
                await group.getByRole("button", { name, exact: true }).click();
                await page.waitForTimeout(300);
                views.push(await measured());
                for (const what of await pageProblems(page, null, settings))
                    found.push(`${device}, ${name}: ${what}`);
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `standings-${view}-${device}.png`),
                        fullPage: true,
                    });
            }
            const [held, now] = views;
            if (held.rows !== now.rows) found.push(`${device}: a row's height differs by view`);
            if (held.top !== now.top) found.push(`${device}: the switch moves between views`);
        } finally {
            await page.close();
        }
    }
    return found;
}

/** Every other screen: the audits are nearly all of this file's time (313 of 341 s here), so
 * league-pages-2.e2e.mjs takes the screens in between, as a file of its own in another job. The
 * checks after the audits are all here. A new screen lands in one half or the other by itself. */
const HALF = Number(process.env.OTC_LEAGUE_HALF ?? 0);

/** How many screens are audited at once. */
const LANES = 3;

/** The checks that are not a screen's audit, each made once. */
async function singleChecks(browser, base) {
    check(
        await practiceSideways(browser, base),
        "on a phone held sideways the practice panel's advice still scrolls",
    );
    await wakeReadsAgain(browser, base);
    await focusKept(browser, base);
    const standings = await weekPlaying(browser, base);
    check(
        standings.length === 0,
        `Standings shows a week being played in both views${standings.length ? `:\n  ${standings.join("\n  ")}` : ""}`,
    );
    const pickups = await pickupRows(browser, base);
    check(
        pickups.length === 0,
        `each pickup is one line, with one player and with two${pickups.length ? `: ${pickups.join("; ")}` : ""}`,
    );
    await newLineShown(browser, base, PHONE);
    await newLineShown(browser, base, SMALL_PHONE);
    const cut = await wholeNames(browser, base);
    check(
        cut.length === 0,
        `the score card says team names whole, with both scores on one line${cut.length ? `: ${cut.join("; ")}` : ""}`,
    );
    const notInView = await firstJobInView(browser, base);
    check(
        notInView.length === 0,
        `the first job on This week is in view and the five buttons fit${notInView.length ? `: ${notInView.join("; ")}` : ""}`,
    );
}

async function main() {
    check(existsSync(join(root, "dist/dashboard/index.html")), "the dashboard has been built");
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    // OTC_COLOR_SCHEME=light runs every check with a light device (the default is dark).
    const colorScheme = process.env.OTC_COLOR_SCHEME === "light" ? "light" : "dark";
    const openPage = browser.newPage.bind(browser);
    browser.newPage = (options = {}) => openPage({ colorScheme, ...options });
    try {
        const problems = [];
        let count = 0;
        // LANES screens at a time: most of each is waiting for the page to settle. What
        // they find is read in the screens' order.
        const lane = lanes(LANES);
        const audit = async (screen, device, settings) => {
            const lines = [];
            const page = await browser.newPage(settings);
            page.setDefaultTimeout(WAIT);
            const errors = [];
            page.on("pageerror", (error) => errors.push(`page error: ${error.message}`));
            try {
                await answerAll(
                    page,
                    screen.extremes,
                    screen.guillotine,
                    screen.fine,
                    screen.state ?? null,
                );
                await page.goto(`${base}${screen.path}`);
                await remember(page);
                await screen.act(page);
                await page.waitForTimeout(200);
                lines.push(
                    ...errors,
                    ...(await pageProblems(page, null, settings)),
                    ...(await brokenHeadings(page)),
                    ...(await clubDiscs(page)),
                    ...(screen.verify ? await screen.verify(page, settings) : []),
                );
                if (SHOTS !== null)
                    await page.screenshot({
                        path: join(SHOTS, `${screen.name}-${device}.png`),
                        fullPage: true,
                    });
            } catch (error) {
                lines.push(error.message.split("\n")[0]);
            } finally {
                await page.close();
            }
            return lines.map((line) => `${screen.name} ${device}: ${line}`);
        };
        const audits = [];
        for (const screen of screens().filter((_, at) => at % 2 === HALF))
            for (const [device, settings] of DEVICES)
                audits.push(lane(() => audit(screen, device, settings)));
        for (const lines of await Promise.all(audits)) {
            problems.push(...lines);
            count += 1;
        }
        if (HALF === 0) await singleChecks(browser, base);
        check(
            problems.length === 0,
            `${count} screens with data pass WCAG 2.1 AA, the target sizes, the screen's width and the chart labels${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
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
