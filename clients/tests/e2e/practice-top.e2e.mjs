// A practice draft on a phone opens at the top of the page: press Start after scrolling
// down to it and the draft's first screen is on the screen, not the middle of the page.
// Drafting from the player list further down never moves the page. A real Chromium at
// 390 x 844 against stand-in routes.
//
//   npm run build:dashboard && node tests/e2e/practice-top.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const DRAFT = `practice-${"ef".repeat(16)}`;
const TEAMS = 12;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const EVERYONE = Array.from({ length: 60 }, (_, i) => ({
    playerId: String(1000 + i),
    name: `Player ${String(i + 1).padStart(3, "0")}`,
    position: ["QB", "RB", "WR", "TE"][i % 4],
    nflTeam: "KC",
    adp: i + 1,
}));

// Rows for "Your team" and "Latest picks": a real draft's page is tall from its first paint.
const ROWS = Array.from({ length: 12 }, (_, i) => ({
    pickNo: i + 1,
    round: 1,
    team: `Team ${i + 1}`,
    isYou: false,
    name: `Player ${String(i + 1).padStart(3, "0")}`,
    position: "RB",
    price: null,
}));

function standIn() {
    const server = { picks: 0 };
    const state = () => ({
        draftId: DRAFT,
        slot: 2,
        managerId: "m2",
        teams: TEAMS,
        rounds: 15,
        picksMade: server.picks,
        totalPicks: TEAMS * 15,
        complete: false,
        yourTurn: true,
        clock: { pickNo: server.picks + 1, round: 1, roundPick: 1, slot: 2, managerId: "m2" },
        clockTeam: "You",
        recent: ROWS,
        mine: ROWS.slice(0, 6),
        leaguemates: [],
        notes: [],
        auction: null,
        byHand: false,
        entered: [],
        canUndo: false,
    });
    const answer = async (route) => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        if (request.method() === "POST" && path === "/api/v1/practice") {
            return json(route, state(), 201);
        }
        if (path.endsWith("/players")) return json(route, { players: EVERYONE });
        if (path.endsWith("/pick")) {
            server.picks += 1;
            return json(route, state());
        }
        return json(route, state());
    };
    return { server, answer };
}

/** The draft spot (#1969): on a small phone a tap takes a seat, the arrows move it, and
 * Start stays on the first screen with 12 teams, above the bar at the bottom. */
async function seatTaken(page, startButton) {
    await page.setViewportSize({ width: PHONE.viewport.width, height: 664 });
    await startButton.waitFor();
    const group = page.getByRole("radiogroup", { name: "Draft spot" });
    const height = () =>
        page.evaluate(() => document.querySelector(".otp-setup").getBoundingClientRect().height);
    const before = await height();
    await group.getByRole("radio", { name: "Spot 5" }).tap();
    check(await group.getByRole("radio", { name: "Spot 5" }).isChecked(), "a tap takes spot 5");
    await group.getByText(/^Your picks: 5, /).waitFor();
    await page.keyboard.press("ArrowRight");
    check(await group.getByRole("radio", { name: "Spot 6" }).isChecked(), "an arrow moves on");
    check((await height()) === before, "choosing a spot doesn't change the form's height");
    const start = await startButton.boundingBox();
    const bar = await barTop(page);
    check(
        start !== null && start.y + start.height <= bar,
        `Start is on the first screen (${JSON.stringify(start)}, bar at ${bar})`,
    );
}

/** Where the bar at the bottom of a phone begins. */
const barTop = (page) =>
    page.evaluate(() => {
        const bars = [...document.querySelectorAll("nav")].filter(
            (nav) => globalThis.getComputedStyle(nav).position === "fixed",
        );
        return Math.min(globalThis.innerHeight, ...bars.map((n) => n.getBoundingClientRect().top));
    });

/** The longest card a small phone gets (#1969): a Sleeper league where which team is yours
 * isn't known, so its list is on the card too. And in season, typed settings, where the note
 * about draft pages shows. Start is above the bar in both. */
async function startInSight(browser, base, { sleeper, day }) {
    const page = await browser.newPage({ ...PHONE, viewport: { width: 390, height: 664 } });
    page.setDefaultTimeout(WAIT);
    await page.route("**/api/v1/**", (route) =>
        route.request().url().includes("/leagues/")
            ? json(route, {
                  teams: Array.from({ length: TEAMS }, (_, i) => ({
                      teamId: String(i + 1),
                      name: `Team Name ${i + 1}`,
                  })),
              })
            : json(route, {}, 404),
    );
    await page.clock.setFixedTime(new Date(day));
    await page.goto(`${base}/practice/`);
    await page.evaluate((id) => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        if (id === null) return;
        store.setItem(
            "ontheclock.setup.v1",
            JSON.stringify({
                source: { kind: "sleeper", id, name: "Sunday League" },
                platform: "sleeper",
                teams: 12,
                scoring: "ppr",
                slot: 3,
                settingsRead: true,
                scoringChecked: true,
            }),
        );
    }, sleeper);
    await page.reload();
    if (sleeper !== null) await page.getByLabel("Which team is yours?").waitFor();
    const startButton = page.getByRole("button", { name: "Start the practice draft" });
    await startButton.waitFor();
    const box = await startButton.boundingBox();
    const bar = await barTop(page);
    check(
        box !== null && box.y + box.height <= bar,
        `Start is above the bar, ${sleeper === null ? "in season" : "team not known"} (${JSON.stringify(box)}, bar at ${bar})`,
    );
    await page.close();
}

async function main() {
    check(existsSync(join(root, "dist/dashboard/index.html")), "the dashboard has been built");
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        const stand = standIn();
        const page = await browser.newPage(PHONE);
        page.setDefaultTimeout(WAIT);
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        // The panel's advice: the recorded channel, sent once the page says hello.
        await page.routeWebSocket(/\/channel$/, (ws) => {
            ws.onMessage(() => {
                for (const message of recorded) ws.send(JSON.stringify(message));
            });
        });
        await page.route("**/api/v1/practice**", stand.answer);
        await page.route("**/api/v1/practice/**", stand.answer);
        // Before the season, when people practice: the in-season note isn't there.
        await page.clock.setFixedTime(new Date("2027-08-15T12:00:00Z"));
        await page.goto(`${base}/practice/`);
        await page.evaluate(() =>
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            ),
        );
        await page.reload();
        const startButton = page.getByRole("button", { name: "Start the practice draft" });
        await seatTaken(page, startButton);
        // On a short screen the form is scrolled when Start is pressed.
        await page.setViewportSize({ width: PHONE.viewport.width, height: 400 });
        await page.evaluate(() => globalThis.scrollTo(0, document.body.scrollHeight));
        check(
            (await page.evaluate(() => globalThis.scrollY)) > 100,
            "the page was scrolled down before the draft started",
        );
        await startButton.tap();
        await page.getByRole("heading", { name: "Practice draft" }).waitFor();
        await page.waitForFunction(() => globalThis.scrollY === 0);
        await page.setViewportSize(PHONE.viewport);
        // The best pick itself, not just the panel's edge, is fully on the first screen.
        const best = page.getByText(/^Best pick (now|as of)/).first();
        await best.waitFor().catch(async (e) => {
            console.log(await page.locator(".otp-advice").innerText());
            throw e;
        });
        const box = await best.boundingBox();
        check(
            box !== null && box.y >= 0 && box.y + box.height <= PHONE.viewport.height,
            `"Best pick now" is fully on the first screen (${JSON.stringify(box)})`,
        );
        // Drafting from further down the list doesn't move the page.
        await page.getByRole("button", { name: "Draft Player 040" }).scrollIntoViewIfNeeded();
        const before = await page.evaluate(() => globalThis.scrollY);
        check(before > 0, "the player list is further down");
        await page.getByRole("button", { name: "Draft Player 040" }).tap();
        await page.waitForFunction(() => document.body.innerText.includes("(2 overall)"));
        check(
            (await page.evaluate(() => globalThis.scrollY)) === before,
            "a pick doesn't move the page",
        );
        check(errors.length === 0, `no page errors: ${errors.join("; ")}`);
        await page.close();
        await startInSight(browser, base, {
            sleeper: "1180000000000000001",
            day: "2027-08-15T12:00:00Z",
        });
        await startInSight(browser, base, { sleeper: null, day: "2026-12-15T12:00:00Z" });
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
