// Every screen people use, opened in a real Chromium and checked for what a small test of one
// component can't see (#1519):
//
// 1. in a Windows contrast theme, the chosen one of every group of choices looks different;
// 2. in a contrast theme, every bar and meter can still be seen;
// 3. one h1 and no skipped heading level, on the live draft page too;
// 4. no two boxes or menus on a page share a name;
// 5. This week and Lineup with games under way, and with the week over, pass the
//    accessibility rules and the target sizes;
// 6. so do the screens of new-screens.mjs, in dark and in light (no other check holds them to
//    the rules).
//
// A new page needs one line in SCREENS (screens.mjs).
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/every-screen.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit and the run stops after five minutes (it took three on a slow CI runner,
// 12-28).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { CALM, DESKTOP, PHONE, WAIT, check, drawn, lanes, pageProblems, serve } from "./audit.mjs";
import { lineupAdvice } from "./league-fixture.mjs";
import { json, rememberFirst } from "./league-answers.mjs";
import { NEW_SCREENS } from "./new-screens.mjs";
import { barProblems, chosenProblems, nameProblems, titleProblems } from "./screen-problems.mjs";
import { SCREENS, TOKEN, answers, openScreen, noPictures, openTab } from "./screens.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after five minutes, giving up");
    process.exit(2);
}, 300_000);

/** Waits for the page to have drawn, and for fades and slides to end. */
async function settled(page) {
    await drawn(page);
    await page.evaluate(() => {
        for (const fade of document.getAnimations())
            if (fade.effect?.getComputedTiming().endTime < 5_000) fade.finish();
    });
    await page.waitForTimeout(150);
}

async function look(browser, bases, screen, device, scheme, forced) {
    const where = `${screen.name} (${scheme}, ${device === PHONE ? "phone" : "desktop"})`;
    const page = await browser.newPage({
        ...device,
        ...CALM,
        colorScheme: scheme,
        forcedColors: forced,
    });
    page.setDefaultTimeout(WAIT);
    try {
        await openScreen(page, bases, screen);
        await settled(page);
        // The shapes shown while a tab loads have no words, so a page can look still with
        // them on it: on a busy machine it was looked at then.
        await page.waitForFunction(() => !document.querySelector(".ots-skel"));
        await settled(page);
        const found = [];
        if (forced === "active") {
            found.push(...(await page.evaluate(chosenProblems)));
            found.push(...(await page.evaluate(barProblems)));
        }
        if (!screen.panel) found.push(...(await page.evaluate(titleProblems)));
        found.push(...(await page.evaluate(nameProblems)));
        return [...new Set(found)].map((line) => `${where}: ${line}`);
    } catch (error) {
        return [`${where}: could not be opened: ${error.message}`];
    } finally {
        await page.close();
    }
}

/** 6: the usual accessibility rules and target sizes on one of new-screens.mjs's screens. */
async function rules(browser, bases, screen, device, scheme) {
    const where = `${screen.name}, rules (${scheme}, ${device === PHONE ? "phone" : "desktop"})`;
    const page = await browser.newPage({ ...device, ...CALM, colorScheme: scheme });
    page.setDefaultTimeout(WAIT);
    try {
        await openScreen(page, bases, screen);
        await settled(page);
        // An open sheet is the screen: what lies under it can't be reached.
        const open = (await page.locator("dialog:modal").count()) > 0 ? "dialog:modal" : null;
        return (await pageProblems(page, open, device)).map((line) => `${where}: ${line}`);
    } catch (error) {
        return [`${where}: could not be opened: ${error.message}`];
    } finally {
        await page.close();
    }
}

/** 3 and 4 on the live draft page, which needs a server that keeps a draft going. */
async function liveDraft(browser) {
    const recorded = JSON.parse(
        readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
    ).filter((message) => message.type !== "report");
    const feed = `espn-${"e".repeat(32)}`;
    const mine = {
        feeds: [{ feedId: feed, leagueName: "Work League", teams: 12, slot: 2, picks: 1 }],
    };
    const { server } = standInServer(recorded, {
        staticDir: join(root, "dist/dashboard"),
        mine: { body: mine, token: TOKEN },
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const found = [];
    try {
        for (const [device, forced] of [
            [DESKTOP, "active"],
            [PHONE, "none"],
        ]) {
            const where = `live draft (${device === PHONE ? "phone" : "desktop"})`;
            const page = await browser.newPage({ ...device, forcedColors: forced });
            page.setDefaultTimeout(WAIT);
            await noPictures(page);
            await page.addInitScript(
                (token) =>
                    globalThis.localStorage.setItem(
                        "ontheclock.dashboard.v1",
                        JSON.stringify({ token, draftId: null, slots: {} }),
                    ),
                TOKEN,
            );
            await page.goto(`http://127.0.0.1:${server.address().port}/`);
            await page.getByRole("button", { name: /Work League/ }).click();
            await page.getByLabel("Best pick now").waitFor();
            await page.waitForTimeout(400);
            const lines = [
                ...(await page.evaluate(titleProblems)),
                ...(await page.evaluate(nameProblems)),
                ...(forced === "active"
                    ? [
                          ...(await page.evaluate(chosenProblems)),
                          ...(await page.evaluate(barProblems)),
                      ]
                    : []),
            ];
            found.push(...lines.map((line) => `${where}: ${line}`));
            await page.close();
        }
    } finally {
        server.closeAllConnections();
        server.close();
    }
    return found;
}

const live = (left, opponentLeft, points) => ({
    points,
    opponentPoints: 85.4,
    left,
    opponentLeft,
    rough: false,
    unscored: false,
    ended: false,
    known: true,
    asOf: null,
});
/** A Sunday with games on, and the same week once it is over. */
const SUNDAYS = [
    ["games under way", "live", { ...lineupAdvice(), live: live(3, 2, 61.4) }],
    [
        "week over",
        "final",
        {
            ...lineupAdvice(),
            holes: [],
            changes: [],
            upside: null,
            closeCalls: [],
            oddsIfTheyFix: null,
            live: live(0, 0, 121.6),
            // An empty spot can still be filled, so a finished week has nobody missing.
            best: lineupAdvice().best.map((spot) => ({
                ...spot,
                player: spot.player ?? lineupAdvice().best[0].player,
            })),
        },
    ],
];

/** 5: the usual accessibility rules on those two, on a phone and a laptop. */
async function sunday(browser, base, [what, stage, advice], label, device, scheme) {
    const where = `${label}, ${what} (${scheme}, ${device === PHONE ? "phone" : "desktop"})`;
    const page = await browser.newPage({ ...device, ...CALM, colorScheme: scheme });
    page.setDefaultTimeout(WAIT);
    try {
        await answers(page);
        await page.route(/\/sleeper\/leagues\/\d+\/lineup(\?|$)/, (route) => json(route, advice));
        await rememberFirst(page);
        await page.goto(`${base}/app/league/`);
        await openTab(page, label);
        await page.locator(`.otl-match[data-stage="${stage}"]`).first().waitFor();
        await settled(page);
        return (await pageProblems(page, null, device)).map((line) => `${where}: ${line}`);
    } catch (error) {
        return [`${where}: could not be opened: ${error.message}`];
    } finally {
        await page.close();
    }
}

async function main() {
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"), "/app");
    const bases = {
        demo: `http://127.0.0.1:${demo.address().port}`,
        dashboard: `http://127.0.0.1:${dashboard.address().port}`,
    };
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const lane = lanes(4);
        const jobs = [];
        for (const screen of SCREENS)
            for (const [device, scheme, forced] of [
                [DESKTOP, "light", "active"],
                [DESKTOP, "dark", "active"],
                [PHONE, "light", "active"],
            ])
                jobs.push(lane(() => look(browser, bases, screen, device, scheme, forced)));
        for (const state of SUNDAYS)
            for (const label of ["This week", "Lineup"])
                for (const [device, scheme] of [
                    [PHONE, "dark"],
                    [DESKTOP, "light"],
                ])
                    jobs.push(
                        lane(() => sunday(browser, bases.dashboard, state, label, device, scheme)),
                    );
        const added = new Set(NEW_SCREENS.map((screen) => screen.name));
        for (const screen of SCREENS.filter((one) => added.has(one.name)))
            for (const [device, scheme] of [
                [PHONE, "dark"],
                [DESKTOP, "light"],
            ])
                jobs.push(lane(() => rules(browser, bases, screen, device, scheme)));
        jobs.push(lane(() => liveDraft(browser)));
        const problems = (await Promise.all(jobs)).flat();
        check(
            problems.length === 0,
            `${SCREENS.length + 5} screens pass${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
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
