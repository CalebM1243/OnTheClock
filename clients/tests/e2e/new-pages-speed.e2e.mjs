// The newer pages on a slow phone (#2272): each answer 400 ms late and the processor four
// times slower. A first visit must not move more than 0.02 when the answer comes; a second
// shows the last answer at once with its age, and keeps it when the server fails or the
// signal is gone. Times are printed, not judged: they vary too much on a shared machine.
//
//   npm run build:dashboard && node tests/e2e/new-pages-speed.e2e.mjs
//
// Made-up answers; nothing reaches the internet.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { EXTRA } from "../../scripts/gate-data.mjs";
import { PHONE, WAIT, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { answers, noPictures, TOKEN } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const DELAY_MS = 400;
const MOST_MOVEMENT = 0.02;
/** Each page, and what shows once its answer is drawn. */
const PAGES = {
    standings: "table",
    schedule: "h2:has-text('NFL schedule')",
    rankings: "main ol, main table",
    trending: "main section",
    offenses: ".otof-card",
    roles: "main section",
    "near-the-goal": ".otng-card",
    touchdowns: "h2:has-text('Scored more')",
    // Who went where is a view of Player news (#3008); its old address only sends on.
    "today/?view=moves": "h2",
    outlook: "main section, main ul",
    injuries: ".oti-games",
    steady: ".ostd-season",
};

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three and a half minutes, giving up");
    process.exit(2);
}, 210_000);
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
const failed = [];
const check = (ok, words) => {
    if (!ok) failed.push(words);
    console.log(`${ok ? "ok" : "FAIL"}: ${words}`);
};

const STEADY = {
    scored: true,
    weeks: 9,
    fewest: 6,
    position: "RB",
    marks: [10, 15, 20],
    starters: 24,
    team: null,
    season: 2026,
    last: false,
    seasons: [2025, 2026],
    started: true,
    countedIn: "half",
    players: [
        {
            playerId: "p0",
            name: "Ada Example",
            team: "KC",
            mine: false,
            games: 9,
            median: 13.8,
            low: 9.1,
            high: 19.4,
            best: 24.6,
            worst: 5.2,
            missed: 0,
            starterWeeks: 6,
            reached: [8, 4, 1],
            played: [{ week: 1, points: 14.2, fewSnaps: false }],
        },
    ],
};

/** How the made-up server behaves on one visit. */
const SERVERS = {
    slow: async (route) => {
        await new Promise((resolve) => setTimeout(resolve, DELAY_MS));
        await route.fallback();
    },
    silent: () => undefined,
    failing: (route) => route.fulfill({ status: 500, json: { detail: "Made up failure" } }),
    offline: (route) => route.abort("internetdisconnected"),
};

async function visit(context, name, how, sizes) {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const session = await context.newCDPSession(page);
    await session.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    await noPictures(page);
    await answers(page);
    for (const [pattern, body] of EXTRA) {
        await page.route(pattern, (route) => route.fulfill({ json: body }));
    }
    await page.route("**/api/v1/**/steady?**", (route) => route.fulfill({ json: STEADY }));
    // Registered last, so it is asked first; "slow" passes the question on.
    await page.route("**/api/v1/**", SERVERS[how]);
    page.on("response", async (response) => {
        if (how !== "slow" || !response.url().includes("/api/v1/")) return;
        const body = await response.body().catch(() => null);
        if (body !== null) sizes.push(body.length);
    });
    const began = Date.now();
    const address = name.includes("?") ? name : `${name}/`;
    await page.goto(`${base}/${address}`, { waitUntil: "commit" });
    return { page, began };
}

async function first(context, name, at) {
    const sizes = [];
    const { page, began } = await visit(context, name, "slow", sizes);
    await page.locator("h1").first().waitFor();
    const frame = Date.now() - began;
    await page.locator(at).first().waitFor();
    const row = Date.now() - began;
    await page.waitForLoadState("networkidle");
    const moved = await page.evaluate(() => globalThis.__moved);
    const size = Math.round(Math.max(0, ...sizes) / 1024);
    console.log(`${name}: frame ${frame} ms, first row ${row} ms, largest answer ${size} kB`);
    check(moved < MOST_MOVEMENT, `${name}: moved ${moved.toFixed(3)} as the answer came`);
    await page.close();
}

async function again(context, name, at, how, words) {
    const { page } = await visit(context, name, how, []);
    const shown = await page
        .getByText(words)
        .first()
        .waitFor()
        .then(() => page.locator(at).first().isVisible())
        .catch(() => false);
    check(shown, `${name}, ${how}: the last answer is shown, and says "${words.source}"`);
    await page.close();
}

async function walk(name, at) {
    const context = await browser.newContext({
        ...PHONE,
        serviceWorkers: "block",
        reducedMotion: "reduce",
    });
    await context.addInitScript((token) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token, draftId: null, slots: {} }),
        );
        globalThis.__moved = 0;
        new globalThis.PerformanceObserver((list) => {
            for (const entry of list.getEntries()) {
                if (!entry.hadRecentInput) globalThis.__moved += entry.value;
            }
        }).observe({ type: "layout-shift", buffered: true });
    }, TOKEN);
    await first(context, name, at);
    await again(context, name, at, "silent", /Checking for newer/);
    await again(context, name, at, "failing", /We couldn't read .* just now/);
    await again(context, name, at, "offline", /We couldn't read .* just now/);
    await context.close();
}

for (const [name, at] of Object.entries(PAGES)) await walk(name, at);

await browser.close();
server.close();
clearTimeout(watchdog);
if (failed.length > 0) {
    console.error(`e2e: ${failed.length} failed`);
    process.exit(1);
}
console.log("e2e: passed");
