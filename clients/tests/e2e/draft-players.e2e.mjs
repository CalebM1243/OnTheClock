// The player view on draft night screens (#1376), on a phone and a desktop, dark and light: a
// practice draft and the live draft page. A tap on a drafted player opens
// what the page holds of him; the view never lies over the clock or a pick button, and
// on the live page it goes when the person's turn starts.
//
//   npm run build:dashboard && node tests/e2e/draft-players.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each. Nothing reaches the internet.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { DESKTOP, PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
/** An iPad held upright. */
const TABLET = { viewport: { width: 768, height: 1024 }, hasTouch: true };
const DRAFT = `practice-${"ef".repeat(16)}`;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after four minutes, giving up");
    process.exit(2);
}, 240_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const ROWS = Array.from({ length: 6 }, (_, i) => ({
    pickNo: i + 1,
    round: 1,
    team: `Team ${i + 1}`,
    isYou: i === 1,
    name: `Drafted Player ${i + 1}`,
    playerId: String(2000 + i),
    nflTeam: "KC",
    position: "RB",
    price: null,
}));
const STATE = {
    draftId: DRAFT,
    slot: 2,
    managerId: "m2",
    teams: 12,
    rounds: 15,
    picksMade: 6,
    totalPicks: 180,
    complete: false,
    yourTurn: false,
    clock: { pickNo: 7, round: 1, roundPick: 7, slot: 7, managerId: "m7" },
    clockTeam: "Team 7",
    recent: ROWS,
    mine: ROWS.filter((row) => row.isYou),
    leaguemates: [],
    notes: [],
    auction: null,
    byHand: false,
    entered: [],
    canUndo: false,
};

async function tour(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    try {
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/api/v1/**", (route) => {
            const path = new URL(route.request().url()).pathname;
            if (path.endsWith("/players")) return json(route, { players: [] });
            if (path.startsWith("/api/v1/board/notes")) return json(route, []);
            if (path.startsWith("/api/v1/practice")) return json(route, STATE);
            return json(route, {}, 404);
        });
        await page.routeWebSocket(/\/channel$/, (ws) => {
            ws.onMessage(() => {
                for (const message of recorded) ws.send(JSON.stringify(message));
            });
        });
        await page.addInitScript((draftId) => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem("ontheclock.practice.draft", draftId);
        }, DRAFT);
        await page.goto(`${base}/practice/`);
        const start = page.getByRole("button", { name: "Start the practice draft" });
        const pick = page.locator(".otp-picks .ot-tap").first();
        await start.or(pick).first().waitFor();
        if (await start.isVisible()) await start.click();
        await pick.waitFor();
        await pick.scrollIntoViewIfNeeded();
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `practice-${device}-${scheme}.png`) });
        await pick.click();
        const sheet = page.locator("dialog.otv");
        await sheet.locator(".otv-tile").first().waitFor();
        // His star, by his name (#3155): one tap puts him on My list.
        const star = sheet.getByRole("button", { name: "On my list" });
        await star.click();
        await sheet.locator('[aria-label="On my list"][aria-pressed="true"]').waitFor();
        await page.waitForTimeout(500); // the sheet slides and fades in
        problems.push(...(await pageProblems(page, "dialog.otv", settings)));
        if (SHOTS !== null)
            await page.screenshot({ path: join(SHOTS, `practice-open-${device}-${scheme}.png`) });
        const view = await sheet.boundingBox();
        const { width, height } = settings.viewport;
        if (view.x < 0 || view.y < 0 || view.x + view.width > width || view.y + 100 > height)
            problems.push(`the view is off the screen (${JSON.stringify(view)})`);
        // An upright tablet has one column: there is nothing to stand beside.
        if (device !== "tablet")
            problems.push(...(await covered(page)).map((what) => `the view covers ${what}`));
        if (device === "desktop") {
            const advice = await page.locator(".otp-advice").boundingBox();
            const box = await sheet.boundingBox();
            if (box.x + box.width > advice.x) problems.push("the view covers the advice");
            const list = await page.locator(".otp-picks").first().boundingBox();
            if (box.x < list.x + list.width - 1) problems.push("the view covers the picks list");
            const dim = await sheet.evaluate(
                (node) => globalThis.getComputedStyle(node, "::backdrop").backgroundColor,
            );
            if (dim !== "rgba(0, 0, 0, 0)") problems.push(`the page is dimmed (${dim})`);
        }
        await page.keyboard.press("Escape");
        await sheet.waitFor({ state: "detached" });
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await context.close();
    }
    return problems.map((line) => `${device} ${scheme}: ${line}`);
}

/** The names of what the open view lies over, of the things a turn is played with. */
function covered(page) {
    return page.evaluate(() => {
        const view = document.querySelector("dialog.otv").getBoundingClientRect();
        const found = [];
        for (const [name, selector] of [
            ["the clock", ".otc-clock"],
            ["the pick button", ".otp-advised button"],
        ])
            for (const element of document.querySelectorAll(selector)) {
                const box = element.getBoundingClientRect();
                const shown = box.width > 0 && box.bottom > 0 && box.top < globalThis.innerHeight;
                const over =
                    box.left < view.right - 1 &&
                    box.right > view.left + 1 &&
                    box.top < view.bottom - 1 &&
                    box.bottom > view.top + 1;
                if (shown && over) found.push(name);
            }
        return [...new Set(found)];
    });
}

async function lookAt(page, settings, shot) {
    const sheet = page.locator("dialog.otv");
    await sheet.locator("h2").waitFor();
    await page.waitForTimeout(500); // the sheet slides and fades in
    const problems = await pageProblems(page, "dialog.otv", settings);
    problems.push(...(await covered(page)).map((what) => `the view covers ${what}`));
    if (SHOTS !== null) await page.screenshot({ path: join(SHOTS, `${shot}.png`) });
    return problems;
}

/** The recorded live draft, as the person in the first spot: after pick 1 they have one
 * player and wait; `turn` then puts them back on the clock. */
async function livePage(browser, base, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const lives = recorded.filter((message) => message.type === "live");
    const second = recorded.indexOf(lives[1]);
    let socket = null;
    try {
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/auth/me", (route) =>
            json(route, { google: false, signedIn: false, email: null }),
        );
        await page.route("**/api/v1/**", (route) => json(route, []));
        await page.routeWebSocket(/\/channel$/, (ws) => {
            socket = ws;
            ws.onMessage(() => {
                for (const message of recorded.slice(second, second + 3))
                    ws.send(JSON.stringify(message));
            });
        });
        await page.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: { 900001: 1 } }),
            );
        });
        await page.goto(`${base}/?draft=900001`);
        await page.locator(".otc-clock").first().waitFor();
        const team = page.locator(".otc-sheet-row .ot-tap").first();
        const footer = page.locator(".otc-foot");
        await team.or(footer).first().waitFor();
        if (!(await team.isVisible())) await footer.click();
        await team.click();
        problems.push(...(await lookAt(page, settings, `live-open-${device}-${scheme}`)));
        const turn = JSON.parse(JSON.stringify(lives[1]));
        turn.snapshot.onTheClock = { ...lives[0].snapshot.onTheClock, pickNo: 4, round: 2 };
        turn.snapshot.version += 1;
        socket.send(JSON.stringify(turn));
        await page.getByText("You're on the clock").first().waitFor();
        await page.locator("dialog.otv").waitFor({ state: "detached" });
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await context.close();
    }
    return problems.map((line) => `live draft ${device} ${scheme}: ${line}`);
}

/** Back closes "My team" and Find before it leaves the draft (#1693). */
async function backCloses(browser, base) {
    const context = await browser.newContext(PHONE);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const back = () => page.evaluate(() => globalThis.history.back());
    try {
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/api/v1/**", (route) => {
            const path = new URL(route.request().url()).pathname;
            if (path.endsWith("/players")) return json(route, { players: [] });
            if (path.startsWith("/api/v1/board/notes")) return json(route, []);
            if (path.startsWith("/api/v1/practice")) return json(route, STATE);
            return json(route, {}, 404);
        });
        await page.routeWebSocket(/\/channel$/, (ws) => {
            ws.onMessage(() => {
                for (const message of recorded) ws.send(JSON.stringify(message));
            });
        });
        await page.addInitScript((draftId) => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
            globalThis.localStorage.setItem("ontheclock.practice.draft", draftId);
        }, DRAFT);
        await page.goto(`${base}/`);
        await page.goto(`${base}/practice/`);
        const start = page.getByRole("button", { name: "Start the practice draft" });
        await start.or(page.locator(".otc-foot")).first().waitFor();
        if (await start.isVisible()) await start.click();
        const footer = page.locator(".otc-foot");
        const mine = page.locator("section.otc-sheet");
        const view = page.locator("dialog.otv");
        const find = page.getByRole("button", { name: "Find a player" }).first();
        const stillHere = () => {
            if (!page.url().includes("/practice/")) problems.push("Back left the draft");
        };

        await footer.click();
        await mine.waitFor();
        await back();
        await mine.waitFor({ state: "detached" });
        stillHere();

        await find.click();
        await page.locator('[aria-label="Find a player"][aria-expanded="true"]').waitFor();
        await back();
        await page.locator('[aria-label="Find a player"][aria-expanded="false"]').waitFor();
        stillHere();

        await footer.click();
        await mine.locator(".ot-tap").first().click();
        await view.waitFor();
        await back();
        await view.waitFor({ state: "detached" });
        if (!(await mine.isVisible())) problems.push("one Back closed two things");
        await back();
        await mine.waitFor({ state: "detached" });
        stillHere();

        // Closed by its own button, it leaves no step behind: the next Back leaves.
        await footer.click();
        await mine.getByRole("button", { name: "Close" }).click();
        await mine.waitFor({ state: "detached" });
        await page.waitForTimeout(300);
        await back();
        await page.waitForURL((url) => !url.pathname.includes("/practice/"));
    } catch (error) {
        problems.push(error.message);
    } finally {
        await context.close();
    }
    return problems.map((line) => `Back on a phone: ${line}`);
}

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        const problems = [];
        for (const [device, settings] of [
            ["desktop", DESKTOP],
            ["phone", PHONE],
            ["tablet", TABLET],
        ])
            for (const scheme of ["dark", "light"])
                for (const screen of device === "tablet" ? [tour] : [tour, livePage])
                    problems.push(...(await screen(browser, base, device, settings, scheme)));
        problems.push(...(await backCloses(browser, base)));
        check(
            problems.length === 0,
            `the player view stays out of the way on draft night screens${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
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
        console.error(error.message);
        process.exit(1);
    });
