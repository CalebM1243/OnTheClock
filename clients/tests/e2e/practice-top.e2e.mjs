// A practice draft on a phone opens at the top of the page: press Start after scrolling
// down to it and the draft's first screen is on the screen, not the middle of the page.
// Drafting from the player list further down never moves the page. A real Chromium at
// 390 x 844 against stand-in routes.
//
//   npm run build:dashboard && node tests/e2e/practice-top.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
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
        slot: 1,
        managerId: "m1",
        teams: TEAMS,
        rounds: 15,
        picksMade: server.picks,
        totalPicks: TEAMS * 15,
        complete: false,
        yourTurn: true,
        clock: { pickNo: server.picks + 1, round: 1, roundPick: 1, slot: 1, managerId: "m1" },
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

async function main() {
    check(existsSync(join(root, "dist/dashboard/index.html")), "the dashboard has been built");
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const stand = standIn();
        const page = await browser.newPage(PHONE);
        page.setDefaultTimeout(WAIT);
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        await page.route("**/api/v1/practice**", stand.answer);
        await page.route("**/api/v1/practice/**", stand.answer);
        await page.goto(`${base}/practice/`);
        await page.evaluate(() =>
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            ),
        );
        await page.reload();
        const startButton = page.getByRole("button", { name: "Start the practice draft" });
        await startButton.scrollIntoViewIfNeeded();
        check(
            (await page.evaluate(() => globalThis.scrollY)) > 100,
            "the Start button is below the fold",
        );
        await startButton.tap();
        await page.getByRole("heading", { name: "Practice draft" }).waitFor();
        await page.waitForFunction(() => globalThis.scrollY === 0);
        // The panel (where the best pick shows) is the top of the page, on the screen.
        const panel = await page.locator(".otp-advice").boundingBox();
        check(
            panel !== null && panel.y >= 0 && panel.y + 100 <= PHONE.viewport.height,
            "the panel with the best pick is on the first screen",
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
