// What the League pages do, in a real Chromium: things to check once each, beside the
// audit of every screen (league-pages.e2e.mjs).
//
//   npm run build:dashboard && node tests/e2e/league-behaviour.e2e.mjs
//
// Nothing reaches the internet: the build is served from 127.0.0.1 and every API call is
// answered by the test. Every wait has a limit, and the whole run is stopped after four
// minutes.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { lineupAdvice, transactionsCard } from "./league-fixture.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { openTab } from "./league-page-tools.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));

const watchdog = setTimeout(() => {
    console.error("e2e: still running after four minutes, giving up");
    process.exit(2);
}, 230_000);
const SHOTS = process.env.OTC_SHOTS ?? null;
const DEVICES = [
    ["desktop", DESKTOP],
    ["phone", PHONE],
    ["360px", SMALL_PHONE],
];

// The Lineup card with a spot to fix: its title on a computer, and on a phone.
const FIX_CARD = /^(Fix first|Do now)$/;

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
    // The Lineup limits hold the whole roster (#2948): four bench and reserve rows under their
    // two headings in the made-up league.
    for (const [device, settings, limit] of [
        ["390 x 844", PHONE, 2400],
        ["1366 x 768", laptop, 1750],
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

/** A League page's own "See also" (#2957): a press opens the page in place with focus on its
 * heading, and Back returns. */
async function seeAlsoOpens(browser, base) {
    const found = [];
    for (const [device, settings] of [
        ["phone", PHONE],
        ["laptop", DESKTOP],
    ]) {
        const page = await browser.newPage(settings);
        page.setDefaultTimeout(WAIT);
        try {
            await answerAll(page, false);
            await page.goto(`${base}/league/`);
            await remember(page);
            await page.reload();
            await openTab(page, "Standings");
            const see = page.getByRole("navigation", { name: "See also" });
            await see.getByRole("button", { name: "Luck", exact: true }).click();
            await page.locator('.ots-frame[data-view="luck"] [data-page-heading]').waitFor();
            await page.waitForFunction(
                () => document.activeElement?.matches("[data-page-heading]"),
                null,
                { timeout: 5000 },
            );
            // Injury luck shares Luck's code, so its heading is not behind a loading line.
            await see.getByRole("button", { name: "Injury luck", exact: true }).click();
            await page.locator('.ots-frame[data-view="injury-luck"] [data-page-heading]').waitFor();
            await page.waitForFunction(
                () => document.activeElement?.textContent === "Injury luck",
                null,
                { timeout: 5000 },
            );
            await page.goBack();
            await page.locator('.ots-frame[data-view="luck"]').waitFor();
            await page.goBack();
            await page.locator('.ots-frame[data-view="standings"]').waitFor();
        } catch (error) {
            found.push(`${device}: ${error.message.split("\n")[0]}`);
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

/** Each check, one after another. */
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
    const also = await seeAlsoOpens(browser, base);
    check(
        also.length === 0,
        `"See also" opens a League page in place and Back returns${also.length ? `: ${also.join("; ")}` : ""}`,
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
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    // OTC_COLOR_SCHEME=light runs every check with a light device (the default is dark).
    const colorScheme = process.env.OTC_COLOR_SCHEME === "light" ? "light" : "dark";
    const openPage = browser.newPage.bind(browser);
    browser.newPage = (options = {}) => openPage({ colorScheme, ...options });
    try {
        await singleChecks(browser, base);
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
