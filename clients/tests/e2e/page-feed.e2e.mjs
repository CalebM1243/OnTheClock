// The draft page reads a followed Sleeper draft itself and hands it to the server (#1461):
// a pick goes over within 3 s, a page hidden for a minute catches up when seen, and with
// Sleeper blocked the board still works through the server. In a real Chromium.
//
//   npm run build:dashboard && node tests/e2e/page-feed.e2e.mjs
//
// Nothing reaches the internet: Sleeper's API is answered here.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const DRAFT = "9001";
const WAIT = 20_000;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`✓ ${what}`);
}

/** Wait (a bounded time) until `done()`. */
async function until(done, what, ms = WAIT) {
    const end = Date.now() + ms;
    while (!done()) {
        if (Date.now() > end) throw new Error(`e2e: timed out waiting until ${what}`);
        await new Promise((resolve) => setTimeout(resolve, 50));
    }
}

/** A page following the draft, with Sleeper answered from `sleeper`. */
async function follow(browser, serverUrl, sleeper) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    context.setDefaultTimeout(WAIT);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.route(/^https:\/\/(sleepercdn\.com|a\.espncdn\.com)\//, (route) => route.abort());
    await page.route(/^https:\/\/api\.sleeper\.app\//, (route) => {
        sleeper.asked.push(route.request().headers());
        if (sleeper.blocked) return route.abort("blockedbyclient");
        const path = new URL(route.request().url()).pathname;
        const body = path.endsWith("/traded_picks")
            ? []
            : path.endsWith("/picks")
              ? Array.from({ length: sleeper.picks }, (_, i) => ({ pick_no: i + 1 }))
              : { draft_id: DRAFT, type: "snake", status: "drafting" };
        return route.fulfill({
            status: 200,
            contentType: "application/json",
            headers: { "access-control-allow-origin": "*" },
            body: JSON.stringify(body),
        });
    });
    await page.goto(`${serverUrl}/?draft=${DRAFT}`);
    await page.getByTestId("otc-panel").waitFor();
    return { context, page, errors };
}

/** What the phone does when it is locked or looked at again. */
const look = (page, state) =>
    page.evaluate((to) => {
        Object.defineProperty(globalThis.document, "visibilityState", {
            configurable: true,
            get: () => to,
        });
        globalThis.document.dispatchEvent(new Event("visibilitychange"));
    }, state);

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const { server, hellos, feeds } = standInServer(recorded, {
        staticDir: dashboard,
        askSleeper: true,
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    const picksIn = (feed) => JSON.parse(feed.body).picks?.length;
    try {
        const sleeper = { picks: 2, blocked: false, asked: [] };
        const { context, page, errors } = await follow(browser, serverUrl, sleeper);
        await until(() => feeds.length > 0 && hellos.length > 0, "the draft is fed and followed");
        check(picksIn(feeds[0]) === 2, "the page hands the draft to the server");
        check(
            sleeper.asked.every((headers) => !headers.cookie && !headers.referer),
            "Sleeper gets no cookie and no page address",
        );

        const made = Date.now();
        sleeper.picks = 3;
        await until(() => picksIn(feeds.at(-1)) === 3, "the pick is handed over", 3_000);
        check(true, `a pick reaches the server within 3 s (${Date.now() - made} ms)`);

        // A locked phone: no timers run for a minute.
        await page.clock.install();
        await look(page, "hidden");
        await page.clock.pauseAt(Date.now() + 1_000);
        sleeper.picks = 5;
        const before = feeds.length;
        await page.clock.fastForward(60_000);
        await look(page, "visible");
        await page.clock.resume();
        await until(
            () => feeds.length > before && picksIn(feeds.at(-1)) === 5,
            "the picks made while hidden are handed over",
            3_000,
        );
        check(true, "hidden for a minute, then shown: the draft catches up at once");
        check(errors.length === 0, `no errors in the page (${errors.join("; ") || "none"})`);
        await context.close();

        const blocked = { picks: 2, blocked: true, asked: [] };
        feeds.length = 0;
        const without = await follow(browser, serverUrl, blocked);
        // The board comes from the server's channel, as before.
        await without.page.getByText("Which team is yours?").waitFor();
        await until(() => feeds.length > 0 && hellos.length === 2, "the server is told");
        check(
            JSON.parse(feeds[0].body).unreadable === true,
            "with Sleeper blocked the board works through the server, which is told to read",
        );
        check(without.errors.length === 0, "and the page has no errors of its own");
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
