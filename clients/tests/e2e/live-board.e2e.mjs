// The live draft page's Board tab, its "Just taken" line and the picks since the person's
// own, in a 12-team, 15-round draft under way: on phones (upright and sideways) and a laptop, dark and light, and with the fifth tab (the report)
// that a finished draft adds.
//
//   npm run build:dashboard && node tests/e2e/live-board.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each. Nothing reaches the internet.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
/** The recorded draft's report, with somebody left over ("Nobody took", #3245). */
const finished = JSON.parse(JSON.stringify(recorded.find((one) => one.type === "report")));
finished.report.left = [
    {
        playerId: "sleeper:4001",
        name: "Left Behind",
        position: "WR",
        nflTeam: "KC",
        points: 120,
        injury: null,
    },
];
const TEAMS = 12;
const ROUNDS = 15;
const MADE = 76;
const NARROW = { viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true };
/** Held sideways: the page scrolls there, so the board needs a height of its own. */
const SIDEWAYS = { viewport: { width: 844, height: 390 }, hasTouch: true, isMobile: true };
const LAPTOP = { viewport: { width: 1366, height: 768 } };
const POSITIONS = ["RB", "WR", "WR", "RB", "TE", "QB", "WR", "RB", "K", "DEF"];
const LAST = ["Gibbs", "St. Brown", "Nabers", "Smith-Njigba", "Hall", "Lamb", "Achane", "Bowers"];
const CLUBS = ["KC", "DET", "NYG", "SEA", "CIN", "DAL", "MIA", "LV"];
/** A plan for the rounds ahead: up to four players in each. */
const PLAN = {
    spot: 9,
    rounds: [7, 8, 9, 10].map((round) => ({
        round,
        players: [0, 1, 2, 3].map((n) => ({
            playerId: `sleeper:${5000 + round * 10 + n}`,
            name: `Planned Player-Name ${round}${n}`,
            position: "RB",
            team: "KC",
        })),
        note: "a back if one falls",
    })),
};
/** A face stands in for the pictures' two servers. */
const FACE =
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="4" r="2" fill="#765"/><circle cx="5" cy="11" r="4" fill="#765"/></svg>';

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

const manager = (slot) => ({
    platformId: `m${slot}`,
    displayName: `Person ${slot}`,
    teamName: slot === 3 ? "The Longest Team Name Allowed" : `Team name ${slot}`,
    draftSlot: slot,
    userId: null,
    hasAccount: null,
    division: null,
});
const columnOf = (pickNo, teams = TEAMS) => {
    const round = Math.ceil(pickNo / teams);
    const inRound = pickNo - (round - 1) * teams;
    return { round, roundPick: inRound, slot: round % 2 === 0 ? teams + 1 - inRound : inRound };
};

/** The recorded message as a bigger draft with `made` picks: everyone's columns filled. */
function live(made, status, teams = TEAMS) {
    const message = JSON.parse(JSON.stringify(recorded.filter((one) => one.type === "live").at(1)));
    const { snapshot } = message;
    const slots = Array.from({ length: teams }, (_, i) => i + 1);
    const { context } = snapshot;
    context.managers = slots.map(manager);
    context.slotToManagerId = Object.fromEntries(slots.map((slot) => [slot, `m${slot}`]));
    Object.assign(context.settings, { teams, rounds: ROUNDS });
    const [pick] = snapshot.picks;
    snapshot.picks = Array.from({ length: made }, (_, i) => {
        const at = columnOf(i + 1, teams);
        const position = POSITIONS[(i * 7) % POSITIONS.length];
        const club = CLUBS[i % CLUBS.length];
        return {
            ...pick,
            pickNo: i + 1,
            round: at.round,
            roundPick: at.roundPick,
            draftSlot: at.slot,
            manager: manager(i === 40 ? 7 : at.slot),
            player: {
                name: position === "DEF" ? "Houston Texans" : `Jaylen ${LAST[i % LAST.length]}`,
                nflTeam: club,
                platformId: String(4000 + i),
                playerKey: `sleeper:${4000 + i}`,
                position,
            },
        };
    });
    const up = columnOf(made + 1, teams);
    snapshot.status = context.status = status;
    snapshot.onTheClock =
        status !== "drafting"
            ? null
            : {
                  managerId: `m${up.slot}`,
                  originalManagerId: `m${up.slot}`,
                  pickNo: made + 1,
                  round: up.round,
                  roundPick: up.roundPick,
                  slot: up.slot,
              };
    const [team] = snapshot.teams;
    snapshot.teams = slots.map((slot) => ({ ...team, managerId: `m${slot}` }));
    snapshot.turns = slots.map((slot) => {
        let next = made + 1;
        while (columnOf(next, teams).slot !== slot) next += 1;
        return { managerId: `m${slot}`, nextPickNo: next, picksBefore: next - made - 1 };
    });
    Object.assign(snapshot, { picksMade: made, picksLeft: teams * ROUNDS - made, version: made });
    return message;
}

/** A report from before the latest picks, which listed two of them: pick 71's player usually
 * goes at 30 (he fell) and pick 75's at 120 (a reach). */
function earlierReport() {
    const message = JSON.parse(JSON.stringify(recorded.find((one) => one.type === "availability")));
    const [player] = message.report.players;
    // The picks before the person's next one (spot 9 has 81), for the board's open squares.
    message.report.managerId = "m9";
    message.report.upcomingPicks = [77, 78, 79, 80].map((pickNo) => ({
        pickNo,
        managerId: `m${columnOf(pickNo).slot}`,
        teamSlot: columnOf(pickNo).slot,
        likely: [0.42, 0.22, 0.11].map((probability, n) => ({
            playerId: `${6000 + pickNo * 3 + n}`,
            name: `Likely Player-Name ${pickNo}${n}`,
            position: n === 0 ? "RB" : "WR",
            nflTeam: "KC",
            probability: pickNo === 80 ? probability / 4 : probability,
        })),
    }));
    message.report.players = [
        { ...player, playerId: "4070", adp: 30.2 },
        { ...player, playerId: "4074", adp: 120 },
    ];
    return message;
}

/** The strip of picks under the clock: whole cells only, none over another, inside the page.
 * Held sideways the words stand there instead. */
async function stripProblems(page, settings) {
    const seen = await page.evaluate(() => {
        const box = document.querySelector(".otd-strip-taken").getBoundingClientRect();
        const cells = [...document.querySelectorAll(".otd-strip-cell")]
            .map((cell) => cell.getBoundingClientRect())
            .filter((at) => at.width > 0 && at.top < box.bottom)
            .sort((a, b) => a.left - b.left);
        return {
            drawn: box.width > 0,
            cells: cells.length,
            lapped: cells.some((at, i) => i > 0 && at.left < cells[i - 1].right - 0.5),
            narrow: cells.some((at) => at.width < 72),
            out: cells.some((at) => at.right > globalThis.innerWidth || at.left < 0),
        };
    });
    if (settings === SIDEWAYS) return seen.drawn ? ["the strip shows on a sideways phone"] : [];
    const least = settings.viewport.width > 1000 ? 5 : 2;
    return [
        ...(seen.cells < least ? [`the strip has ${seen.cells} cells, not ${least} or more`] : []),
        ...(seen.lapped ? ["cells of the strip lie over each other"] : []),
        ...(seen.narrow ? ["a cell of the strip is too narrow to read"] : []),
        ...(seen.out ? ["the strip runs off the page"] : []),
    ];
}

/** "Since your pick": the twelve picks made since ours (the 64th), with what stands out. */
async function sinceProblems(page, settings) {
    const list = page.getByRole("list", { name: "Since your pick" });
    await list.waitFor();
    await page.waitForTimeout(300);
    const seen = await page.evaluate(() => {
        const rows = [...document.querySelectorAll(".otd-since-row")];
        const cut = [...document.querySelectorAll(".otd-since-row *, .otd-board-switch *")]
            .filter((part) => part.children.length === 0 && part.scrollWidth > part.clientWidth + 1)
            .map((part) => part.textContent);
        return {
            first: rows[0]?.querySelector(".otd-since-no")?.textContent,
            last: rows.at(-1)?.querySelector(".otd-since-no")?.textContent,
            count: rows.length,
            gaps: rows.map((row) => row.querySelector(".otd-since-gap")?.firstChild?.textContent),
            cut,
            line: document.querySelector(".otc-taken-since")?.textContent,
            switch: [...document.querySelectorAll(".otd-board-switch button")].map((button) =>
                Math.round(button.getBoundingClientRect().height),
            ),
        };
    });
    const problems = await pageProblems(page, null, settings);
    if (seen.count !== 12) problems.push(`${seen.count} picks since ours, not 12`);
    if (seen.first !== "7.04" || seen.last !== "6.05")
        problems.push(`the list runs from ${seen.first} to ${seen.last}`);
    if (seen.gaps[1] !== "45 picks early" || seen.gaps[5] !== "41 picks late")
        problems.push(`the distances read ${JSON.stringify(seen.gaps)}`);
    if (seen.gaps.filter(Boolean).length !== 2) problems.push("a distance without a usual pick");
    if (!/12 since your pick$/.test(seen.line ?? "")) problems.push(`the line says "${seen.line}"`);
    for (const words of seen.cut) problems.push(`"${words}" is cut off in the list`);
    const least = settings.hasTouch ? 44 : 36;
    if (seen.switch.some((high) => high < least))
        problems.push(`the board's switch is ${seen.switch.join(" and ")} px high`);
    return problems;
}

/** The tabs' words: none cut off, and none under the next one. */
const tabsCut = (page) =>
    page.evaluate(() =>
        [...document.querySelectorAll(".otc-tab")]
            .filter((tab) => tab.scrollWidth > tab.clientWidth)
            .map((tab) => `the tab "${tab.textContent}" is cut off`),
    );

/** The person's own plan stands in the panel, under the advice: it takes neither the panel's
 * width nor the advice's room. A phone held sideways has no room for it. */
async function planProblems(page, settings) {
    const card = page.getByRole("region", { name: "Your plan" });
    if (settings === SIDEWAYS)
        return (await card.isVisible()) ? ["the plan shows on a phone held sideways"] : [];
    await card.waitFor();
    const seen = await page.evaluate(() => {
        const size = (part) => document.querySelector(part).getBoundingClientRect();
        const [panel, plan, body] = [".otc", ".otc-plan", ".otc-body"].map(size);
        return {
            page: document.querySelector("#app").clientWidth,
            panel: panel.width,
            over: body.bottom - plan.top,
            share: body.height / globalThis.innerHeight,
        };
    });
    const problems = [];
    if (settings.isMobile && seen.panel < seen.page)
        problems.push(`with a plan the panel is ${seen.panel} px of ${seen.page}`);
    if (seen.over > 1) problems.push("the plan covers the advice");
    if (seen.share < 0.25)
        problems.push(`the advice has ${Math.round(seen.share * 100)}% of the height`);
    return problems;
}

async function boardProblems(page, settings) {
    const box = page.getByRole("region", { name: "Draft board" });
    await box.locator("img.otp-face").first().waitFor();
    await page.waitForTimeout(400);
    const seen = await box.evaluate((node) => {
        const frame = node.getBoundingClientRect();
        const inside = (cell) => {
            const at = cell?.getBoundingClientRect();
            return at !== undefined && at.left >= frame.left - 1 && at.right <= frame.right + 1;
        };
        return {
            over: node.scrollWidth - node.clientWidth,
            now: inside(node.querySelector("td[data-now]")),
            next: node.querySelectorAll("td[data-next]").length,
            high: node.clientHeight,
        };
    });
    const problems = await pageProblems(page, null, settings);
    if (!seen.now) problems.push("the pick on the clock is not in view");
    if (seen.next !== 1) problems.push(`${seen.next} cells marked as the next pick`);
    if (seen.high < 200) problems.push(`the board is only ${seen.high} px high`);
    if (!settings.isMobile && seen.over > 0) problems.push(`the board runs ${seen.over} px over`);
    return problems;
}

/** The open squares before the person's turn name who is likely to go, their own carry
 * the plan, and a tap opens the three likeliest. */
async function guessProblems(page, settings, shot) {
    const box = page.getByRole("region", { name: "Draft board" });
    await box.locator('td[data-guess="plan"]').first().waitFor();
    const likely = box.locator('td[data-guess="likely"] button');
    const count = await likely.count();
    if (count !== 4) return [`${count} squares say a likely pick, not 4`];
    await likely.first().click();
    const card = page.getByRole("region", { name: "Likely pick" });
    await card.waitFor();
    const problems = await pageProblems(page, null, settings);
    await shot("likely");
    await card.getByRole("button", { name: "Close" }).click();
    return problems;
}

/** Late in the draft: the round under way is brought into the box, a pause leaves the board
 * where it is, and so does a new round once the person has scrolled up to read. */
async function scrollProblems(page, tell) {
    const box = page.getByRole("region", { name: "Draft board" });
    const at = () => box.evaluate((node) => Math.round(node.scrollTop));
    const show = async (made, status) => {
        tell(made, status);
        await page.waitForFunction(
            ([count, words]) =>
                document.querySelectorAll(".otp-board-grid td[data-pos]").length === count &&
                document.querySelector(".otc-clock-head").textContent.includes(words),
            [made, status === "paused" ? "paused" : "up in"],
        );
        await page.waitForTimeout(100);
        return at();
    };
    const problems = [];
    const under = await show(130, "drafting");
    const inBox = await box.evaluate((node) => {
        const cell = node.querySelector("td[data-now]");
        const { scrollTop, clientHeight } = node;
        return cell.offsetTop >= scrollTop && cell.offsetTop < scrollTop + clientHeight;
    });
    if (!inBox) problems.push("in round 11 the pick on the clock is out of the board's box");
    const paused = await show(130, "paused");
    if (paused !== under) problems.push(`a pause moved the board from ${under} to ${paused}`);
    await box.evaluate((node) => (node.scrollTop = 0));
    const read = await show(133, "drafting");
    if (read !== 0) problems.push(`a new round took the reader from the top to ${read}`);
    return problems;
}

/** A big monitor shows the board, the advice and the team at once, from 1680 px wide and 900
 * high: what is where at each size, and that the chosen tab lives through a resize. */
async function monitorProblems(page, settings, tell, shot) {
    if (settings !== LAPTOP) return [];
    const problems = [];
    await page.getByRole("tab", { name: "Who lasts" }).click();
    const sizes = [
        [1280, 1000, false],
        [1680, 880, false],
        [1680, 900, true],
        [1920, 1080, true],
        [2560, 1440, true],
        [1300, 900, false],
        [1920, 1080, true],
    ];
    for (const [width, height, wide] of sizes) {
        await page.setViewportSize({ width, height });
        for (const teams of wide ? [10, 14, 12] : [12]) {
            tell(MADE, "drafting", teams);
            await page.waitForTimeout(300);
            const seen = await page.evaluate(() => {
                const at = (part) => document.querySelector(part)?.getBoundingClientRect();
                const box = at(".otc-board-col .otp-grid-box");
                const mine = at(".otc-board-col thead th[data-mine]");
                const tabs = [...document.querySelectorAll(".otc-tab")].map((t) => t.textContent);
                return {
                    wide: document.querySelector(".otc").hasAttribute("data-board"),
                    over: document.documentElement.scrollWidth - globalThis.innerWidth,
                    board: box?.height ?? 0,
                    mine: box && mine && mine.left >= box.left - 1 && mine.right <= box.right + 1,
                    sideways: (() => {
                        const grid = document.querySelector(".otc-board-col .otp-grid-box");
                        return grid === null ? 0 : grid.scrollWidth - grid.clientWidth;
                    })(),
                    middle: at(".otc-main").width,
                    order: [".otc-board-col", ".otc-main", ".otc-rail-team"].map((p) => at(p)?.x),
                    tabs,
                    chosen: document.querySelector('.otc-tab[aria-selected="true"]')?.textContent,
                };
            });
            const where = `${width}x${height}, ${teams} teams`;
            if (seen.wide !== wide) problems.push(`${where}: the board is beside: ${seen.wide}`);
            if (seen.over > 0) problems.push(`${where}: the page is ${seen.over} px too wide`);
            if (seen.tabs.includes("Board") === wide) problems.push(`${where}: tabs ${seen.tabs}`);
            if (seen.chosen !== "Who lasts") problems.push(`${where}: on the tab ${seen.chosen}`);
            if (!wide) continue;
            if (seen.board < 300) problems.push(`${where}: the board is ${seen.board} px high`);
            if (width >= 1920 && teams <= 12 && seen.sideways > 0)
                problems.push(`${where}: the board runs ${seen.sideways} px over`);
            if (!seen.mine) problems.push(`${where}: the person's column is out of sight`);
            if (seen.middle > 701) problems.push(`${where}: the advice is ${seen.middle} px`);
            if (!(seen.order[0] < seen.order[1] && seen.order[1] < seen.order[2]))
                problems.push(`${where}: the parts stand at ${seen.order}`);
            if (teams === 10 && width === 1920) await shot("monitor-ten-teams");
            if (teams === 12) {
                const at = { ...settings, viewport: { width, height } };
                problems.push(...(await pageProblems(page, null, at)));
                await shot(`monitor-${width}`);
            }
        }
    }
    await page.setViewportSize(settings.viewport);
    await page.getByRole("tab", { name: "Board" }).click();
    return problems;
}

/** "Big screen", for a TV: the board alone, every team across, a new pick held up, and
 * Escape back to the page. No button on a screen too narrow to be joined to one. */
async function bigProblems(page, settings, tell, shot) {
    const button = page.getByRole("button", { name: "Big screen" });
    if (settings.viewport.width < 1024)
        return (await button.isVisible()) ? ["a narrow screen offers the big screen"] : [];
    const problems = [];
    const choice = page.locator(".otd-board-switch");
    if ((await choice.count()) > 0) {
        const [a, b] = await Promise.all([choice.boundingBox(), button.boundingBox()]);
        if (b.y > a.y + a.height || a.y > b.y + b.height)
            problems.push("the big screen button is not on the choice's row");
    }
    for (const size of [settings.viewport, { width: 1920, height: 1080 }]) {
        await page.setViewportSize(size);
        tell(MADE, "drafting");
        await button.click();
        const screen = page.getByRole("dialog", { name: "Big screen draft board" });
        await screen.locator("img.otp-face").first().waitFor();
        tell(MADE + 1, "drafting");
        await screen.locator(".otd-big-card").waitFor();
        await page.waitForTimeout(400);
        await shot(`big-pick-${size.width}`);
        await screen.locator(".otd-big-card").waitFor({ state: "detached" });
        const seen = await screen.evaluate((node) => {
            const box = node.querySelector(".otp-grid-box");
            return {
                width: node.getBoundingClientRect().width,
                over: box.scrollWidth - box.clientWidth,
                private: node.querySelectorAll("[data-mine], [data-next], .otc, button").length,
                board: box.clientHeight,
                page: globalThis.innerWidth,
            };
        });
        await shot(`big-${size.width}`);
        if (seen.width < seen.page) problems.push("the big screen does not fill the window");
        if (seen.over > 0) problems.push(`the big board runs ${seen.over} px over`);
        if (seen.private !== 1)
            problems.push(`${seen.private} marks or buttons on the TV, not Close alone`);
        if (seen.board < size.height / 2) problems.push(`the big board is ${seen.board} px high`);
        await page.keyboard.press("Escape");
        await screen.waitFor({ state: "detached" });
        const back = page.waitForFunction(
            () => document.activeElement?.textContent === "Big screen",
        );
        if (!(await back.catch(() => null))) problems.push("focus did not return to the button");
    }
    await page.setViewportSize(settings.viewport);
    return problems;
}

async function tour(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const shot = async (what) => {
        if (SHOTS === null) return;
        await page.screenshot({ path: join(SHOTS, `${what}-${device}-${scheme}.png`) });
    };
    let socket = null;
    try {
        await page.route(/sleepercdn|espncdn/, (route) =>
            route.fulfill({ status: 200, contentType: "image/svg+xml", body: FACE }),
        );
        await page.route("**/auth/me", (route) =>
            route.fulfill({ json: { google: false, signedIn: false, email: null } }),
        );
        await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
        await page.route("**/api/v1/plans/*", (route) => route.fulfill({ json: PLAN }));
        await page.routeWebSocket(/\/channel$/, (ws) => {
            socket = ws;
            ws.onMessage(() => {
                ws.send(JSON.stringify(live(MADE, "drafting")));
                ws.send(JSON.stringify(earlierReport()));
            });
        });
        await page.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: { 900001: 9 } }),
            );
        });
        await page.goto(`${base}/?draft=900001`);
        const line = page.locator(".otc-taken");
        await line.waitFor();
        problems.push(...(await planProblems(page, settings)));
        await shot("taken");
        problems.push(...(await stripProblems(page, settings)));
        problems.push(...(await tabsCut(page)));
        // The line opens the picks since ours; the whole board is beside them.
        await line.click();
        problems.push(...(await sinceProblems(page, settings)));
        await shot("since");
        await page.getByRole("radio", { name: "Whole board" }).click();
        problems.push(...(await boardProblems(page, settings)));
        await shot("board");
        problems.push(...(await guessProblems(page, settings, shot)));
        const tell = (made, status, teams) =>
            socket.send(JSON.stringify(live(made, status, teams)));
        problems.push(...(await bigProblems(page, settings, tell, shot)));
        problems.push(...(await monitorProblems(page, settings, tell, shot)));
        tell(MADE, "drafting");
        problems.push(...(await scrollProblems(page, tell)));
        socket.send(JSON.stringify(live(TEAMS * ROUNDS, "complete")));
        socket.send(JSON.stringify(finished));
        await page.getByRole("tab", { name: "Report" }).click();
        await page.getByRole("heading", { name: "Nobody took" }).waitFor();
        problems.push(...(await pageProblems(page, null, settings)));
        problems.push(...(await tabsCut(page)));
        await page.getByRole("tab", { name: "Board" }).click();
        await page.waitForTimeout(400);
        problems.push(...(await pageProblems(page, null, settings)));
        await shot("finished");
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await context.close();
    }
    return problems.map((problem) => `${device} ${scheme}: ${problem}`);
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    const problems = [];
    try {
        for (const [device, settings] of Object.entries({
            phone: PHONE,
            narrow: NARROW,
            sideways: SIDEWAYS,
            laptop: LAPTOP,
        }))
            for (const scheme of ["dark", "light"])
                problems.push(...(await tour(browser, base, device, settings, scheme)));
    } finally {
        await browser.close();
        server.close();
    }
    for (const line of problems) console.error(line);
    check(
        problems.length === 0,
        `the live board reads well everywhere (${problems.length} faults)`,
    );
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
