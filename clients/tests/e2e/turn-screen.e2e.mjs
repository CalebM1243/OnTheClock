// The person's turn on the live Draft page, with a toss-up of three: without scrolling, a
// phone (390 x 700) shows the pick, the toss-up, one reason, whom they'd get next and a
// whole other option; a laptop (1366 x 768) shows two. "Who lasts" on the phone shows three
// players. On a round 5 defense the heading "Why a defense now" has to fit as well. (#3247: the card grew piece by piece until the next names fell out of sight.)
//
//   npm run build:dashboard && node tests/e2e/turn-screen.e2e.mjs
//
// Nothing here reaches the internet. OTC_SHOTS=<folder> keeps pictures, dark and light.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { CALM, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
const last = (type) => {
    const one = recorded.filter((message) => message.type === type).at(type === "live" ? 1 : -1);
    return JSON.parse(JSON.stringify(one));
};

const TEAMS = 12;
const ROUNDS = 15;
const SLOT = 5;
/** The person's pick, 5.05. */
const PICK = 53;
const SHOTS = process.env.OTC_SHOTS ?? null;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const NAMES = [
    ["Quinshon Judkins", "RB", "CLE"],
    ["Bucky Irving", "RB", "TB"],
    ["Jaylen Waddle", "WR", "MIA"],
    ["Travis Kelce", "TE", "KC"],
    ["Marvin Harrison Jr.", "WR", "ARI"],
    ["James Cook III", "RB", "BUF"],
    ["Jayden Daniels", "QB", "WAS"],
    ["DeVonta Smith", "WR", "PHI"],
    ["Breece Hall", "RB", "NYJ"],
    ["Sam LaPorta", "TE", "DET"],
    ["Zay Flowers", "WR", "BAL"],
    ["Joe Burrow", "QB", "CIN"],
];

const column = (pickNo) => {
    const round = Math.ceil(pickNo / TEAMS);
    const inRound = pickNo - (round - 1) * TEAMS;
    return { round, roundPick: inRound, slot: round % 2 === 0 ? TEAMS + 1 - inRound : inRound };
};

function board() {
    const message = last("live");
    const { snapshot } = message;
    const { context } = snapshot;
    const slots = Array.from({ length: TEAMS }, (_, i) => i + 1);
    const [first] = context.managers;
    const manager = (slot) => ({ ...first, managerId: `m${slot}`, displayName: `Team ${slot}` });
    context.managers = slots.map(manager);
    context.slotToManagerId = Object.fromEntries(slots.map((slot) => [slot, `m${slot}`]));
    Object.assign(context.settings, { teams: TEAMS, rounds: ROUNDS });
    const [pick] = snapshot.picks;
    snapshot.picks = Array.from({ length: PICK - 1 }, (_, i) => {
        const at = column(i + 1);
        return {
            ...pick,
            pickNo: i + 1,
            round: at.round,
            roundPick: at.roundPick,
            draftSlot: at.slot,
            manager: manager(at.slot),
            player: {
                ...pick.player,
                name: `Player ${i + 1}`,
                platformId: String(4000 + i),
                playerKey: `sleeper:${4000 + i}`,
            },
        };
    });
    context.roster.slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 };
    snapshot.status = context.status = "drafting";
    snapshot.onTheClock = {
        managerId: `m${SLOT}`,
        originalManagerId: `m${SLOT}`,
        pickNo: PICK,
        ...column(PICK),
    };
    const [team] = snapshot.teams;
    snapshot.teams = slots.map((slot) => ({ ...team, managerId: `m${slot}` }));
    snapshot.turns = slots.map((slot) => {
        let next = PICK;
        while (column(next).slot !== slot) next += 1;
        return { managerId: `m${slot}`, nextPickNo: next, picksBefore: next - PICK };
    });
    Object.assign(snapshot, {
        picksMade: PICK - 1,
        picksLeft: TEAMS * ROUNDS - PICK + 1,
        version: PICK - 1,
    });
    return message;
}

const id = (i) => `sleeper:${100 + i}`;

/** `first`: who leads the toss-up in place of the running back. */
function advice(first) {
    const message = last("advice");
    const served = message.advice;
    const [option] = served.advice.options;
    served.advice.orderedBy = "planner";
    served.advice.options = [first ?? NAMES[0], ...NAMES.slice(1)].map(
        ([name, position, nflTeam], i) => ({
            ...option,
            playerId: id(i),
            name,
            position,
            nflTeam,
            slot: position,
            behindBest: i < 3 ? i * 0.4 : 14 + i,
            stays: 0.06 * (i + 1),
        }),
    );
    const turn = (pickNo, position, name, times) => ({
        pickNo,
        position,
        runs: 100,
        times,
        players: [{ playerId: id(20), name, times, nflTeam: null }],
    });
    served.advice.nextPicks = [
        [turn(68, "TE", "Harold Fannin", 55), turn(77, "WR", "Jayden Reed", 38)],
        [turn(68, "RB", "Kyle Monangai", 49), turn(77, "RB", "Tyjae Spears", 34)],
        [turn(68, "WR", "Mike Evans", 44), turn(77, "RB", "Tyjae Spears", 33)],
    ].map((turns, i) => ({ playerId: id(i), turns }));
    // What waiting costs, at the four positions a draft has on most turns.
    const waiting = [
        ["RB", 251, 229],
        ["QB", 310, 298],
        ["TE", 180, 170],
        ["WR", 240, 233],
    ].map(([position, now, later]) => ({
        position,
        now,
        later,
        have: 0,
        spots: 1,
        full: false,
    }));
    served.waiting = waiting;
    message.planPending = false;
    Object.assign(message, {
        advice: {
            ...message.advice,
            managerId: `m${SLOT}`,
            waiting,
            pickNo: PICK,
            followingPickNo: 68,
            onTheClock: true,
            engineVersion: PICK - 1,
            oddsEngineVersion: PICK - 1,
        },
    });
    return message;
}

function odds() {
    const message = last("availability");
    const { report } = message;
    const [player] = report.players;
    Object.assign(report, {
        managerId: `m${SLOT}`,
        onTheClock: true,
        engineVersion: PICK - 1,
        nextPickNo: PICK,
        followingPickNo: 68,
        players: NAMES.map(([name, position, nflTeam], i) => ({
            ...player,
            playerId: id(i),
            name,
            position,
            nflTeam,
            adp: PICK + i,
            pNext: 1,
            pFollowing: Math.min(0.9, 0.08 * (i + 1)),
        })),
    });
    return message;
}

/** A fresh headline about the first and third of the toss-up (#3267). */
function headlines() {
    const about = (i, title) => ({
        time: new Date(Date.now() - 2 * 3_600_000).toISOString(),
        site: "example.com",
        title,
        url: `https://example.com/story-${i}`,
        players: [
            {
                playerId: id(i).replace("sleeper:", ""),
                espnId: null,
                name: NAMES[i][0],
                position: NAMES[i][1],
                team: NAMES[i][2],
            },
        ],
    });
    return {
        headlines: [
            about(0, "Judkins leaves practice early with an ankle injury"),
            about(2, "Waddle expected to play on Sunday, coach says"),
        ],
        lastRead: new Date().toISOString(),
        next: null,
    };
}

/** How many rows of the table stand whole on the screen, unscrolled, over the foot. */
const rowsInSight = (page, table) =>
    page.evaluate((selector) => {
        const foot = document.querySelector(".otc-foot")?.getBoundingClientRect();
        const floor = Math.min(globalThis.innerHeight, foot?.top || globalThis.innerHeight);
        return [...document.querySelectorAll(selector)].filter((row) => {
            const at = row.getBoundingClientRect();
            return at.height > 0 && at.top >= 0 && at.bottom <= floor + 0.5;
        }).length;
    }, table);

async function turn(browser, base, viewport, scheme, name, first) {
    const phone = viewport.width < 600;
    const context = await browser.newContext({
        ...CALM,
        viewport,
        colorScheme: scheme,
        hasTouch: phone,
        isMobile: phone,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const faults = [];
    page.on("pageerror", (error) => faults.push(error.message));
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: false, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/v1/headlines*", (route) => route.fulfill({ json: headlines() }));
    await page.routeWebSocket(/\/channel$/, (ws) => {
        ws.onMessage(() => {
            for (const message of [board(), odds(), advice(first)])
                ws.send(JSON.stringify(message));
        });
    });
    await page.addInitScript((slot) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: { 900001: slot } }),
        );
    }, SLOT);
    const shot = async (what) => {
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `${what}-${name}-${scheme}.png`) });
    };
    try {
        await page.goto(`${base}/?draft=900001`);
        await page.getByRole("button", { name: "Show who" }).waitFor();
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(500);
        await shot("turn");
        const news = page.getByRole("button", { name: /^News:/ });
        await news.waitFor();
        check(
            (await rowsInSight(page, ".otd-news-chip")) === 1,
            `${name} ${scheme}: the news button is in sight`,
        );
        const whole = await rowsInSight(
            page,
            '.otc-table[aria-label="Other options"] .otc-row, .otc-level-tile',
        );
        const others = await rowsInSight(page, '.otc-table[aria-label="Other options"] .otc-row');
        if (first !== undefined)
            check(
                await page.getByText("Why a defense now").isVisible(),
                `${name} ${scheme}: the heading on an early defense`,
            );
        check(whole - others === 3, `${name} ${scheme}: the toss-up's three are in sight`);
        for (const [what, part] of [
            ["the pick", ".otc-card-lead .otc-best-name"],
            ["a reason", ".otc-card-lead .otc-reasons li"],
            ["whom you'd get next", ".otd-next-says p"],
        ]) {
            const seen = await rowsInSight(page, part);
            check(seen > 0, `${name} ${scheme}: ${what} is in sight`);
        }
        const least = phone ? 1 : 2;
        check(others >= least, `${name} ${scheme}: ${others} other options whole, ${least} needed`);
        await news.click();
        await page.getByRole("link", { name: /ankle injury/ }).waitFor();
        await shot("news");
        await news.click();
        await page.getByRole("button", { name: "Show who" }).click();
        await page.getByRole("table", { name: "Who you'd probably get next" }).waitFor();
        await shot("open");
        if (phone) {
            await page.getByRole("tab", { name: "Who lasts" }).click();
            await page.waitForTimeout(400);
            await shot("who-lasts");
            const players = await rowsInSight(page, ".otc-body .otc-row");
            check(players >= 3, `${name} ${scheme}: Who lasts shows ${players} players, 3 needed`);
            await page.getByRole("tab", { name: "Board" }).click();
            await page.waitForTimeout(600);
            await shot("board");
        }
    } finally {
        await context.close();
    }
    check(faults.length === 0, `${name} ${scheme}: no page errors (${faults.join("; ")})`);
}

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
try {
    const phone = { width: 390, height: 700 };
    await turn(browser, base, phone, "dark", "phone-defense", ["Los Angeles Rams", "DEF", "LAR"]);
    for (const scheme of ["dark", "light"]) {
        await turn(browser, base, phone, scheme, "phone");
        await turn(browser, base, { width: 390, height: 844 }, scheme, "tall-phone");
        await turn(browser, base, { width: 1366, height: 768 }, scheme, "laptop");
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
