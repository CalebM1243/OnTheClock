// The built dashboard page on a phone-sized screen in a real Chromium, end to end:
// served from the same (stand-in) server it then follows a draft on, as the backend
// will serve it.
//
//   npm run build:dashboard && node tests/e2e/dashboard.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is
// stopped after two minutes whatever happens.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
// The recording ends with the draft report the backend sends once a draft is over.
// These tests follow a draft under way, so the stand-in server leaves it out.
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
/** The stats the backend serves (the stats page's data). */
const scoreboard = JSON.parse(
    readFileSync(join(root, "../backend/src/ontheclock/showcase/scoreboard.json"), "utf8"),
);
/** The strategies the backend serves (the strategies page's data). */
const strategies = JSON.parse(
    readFileSync(join(root, "../backend/src/ontheclock/showcase/strategies.json"), "utf8"),
);
const TOKEN = "e2e-token-0123456789";
const FEED = `espn-${"e".repeat(32)}`;
/** One open ESPN draft, the person's team in column 2 (the recorded messages' team). */
const MINE = {
    feeds: [{ feedId: FEED, leagueName: "Work League", teams: 12, slot: 2, picks: 1 }],
};
const WAIT = 20_000;
/** The least height, in CSS pixels, of anything a thumb has to hit. */
const TOUCH = 40;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** The last step that passed: says when an error in the page came. */
let passed = "the start";

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    passed = what;
    console.log(`ok: ${what}`);
}

/** A stranger (nothing saved) opens on the front page: this gives it a key, which takes
 * the person to the League page, and then opens the draft page. */
async function giveKey(page) {
    // The front page opens the key box by itself once the server says it has no Google sign-in.
    await page.getByRole("heading", { level: 1 }).waitFor();
    await page.waitForLoadState("networkidle");
    if (!(await page.getByLabel("Access key").isVisible())) {
        await page.getByText("I have an access key").tap();
    }
    await page.getByLabel("Access key").fill(TOKEN);
    // Where the key leads: a page this check has no answers for.
    await page.route("**/league/", (route) =>
        route.fulfill({
            contentType: "text/html",
            body: "<meta name=viewport content=width=device-width><title>League</title><style>@view-transition { navigation: auto }</style>",
        }),
    );
    await page.getByRole("button", { name: "Use this key" }).tap();
    await page.waitForURL(/\/league\/$/);
    await page.goto(new URL("../", page.url()).href);
    await page.getByRole("button", { name: "Follow the draft" }).waitFor();
}

/** The page is no wider than the screen: nothing to scroll sideways to. */
async function fits(page) {
    return page.evaluate(
        () => document.scrollingElement.scrollWidth <= document.documentElement.clientWidth,
    );
}

/** Every player's second line (team and role, such as "Could start at FLEX") is
 * shown whole: wrapped rather than cut off with an ellipsis. */
async function uncut(page) {
    return page.evaluate(() =>
        [...document.querySelectorAll(".otc-player-sub")].every(
            (e) => e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1,
        ),
    );
}

/** The shortest of the elements matching `selector` that are shown. */
async function shortest(page, selector) {
    return page.evaluate((s) => {
        const heights = [...document.querySelectorAll(s)]
            .map((e) => e.getBoundingClientRect())
            .filter((box) => box.width > 0)
            .map((box) => box.height);
        return heights.length === 0 ? 0 : Math.min(...heights);
    }, selector);
}

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const answers = {
        refuseChannel: false,
        staticDir: dashboard,
        askSleeper: true,
        stats: { body: scoreboard, token: TOKEN },
        strategies: { body: strategies, token: TOKEN },
        mine: { body: MINE, token: TOKEN },
    };
    const { server, hellos } = standInServer(recorded, answers);
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        const context = await browser.newContext({
            viewport: { width: 390, height: 844 },
            deviceScaleFactor: 1,
            isMobile: true,
            hasTouch: true,
        });
        context.setDefaultTimeout(WAIT);
        // A stand-in for the browser's Wake Lock (headless Chromium has no screen to
        // keep on): counts the locks the page holds, so the test can see the screen is
        // kept on while a draft is followed, and let go of after.
        await context.addInitScript(() => {
            const held = new Set();
            globalThis.__wakeLocks = held;
            Object.defineProperty(globalThis.navigator, "wakeLock", {
                value: {
                    request: async () => {
                        const sentinel = {
                            release: async () => void held.delete(sentinel),
                            addEventListener: () => undefined,
                        };
                        held.add(sentinel);
                        return sentinel;
                    },
                },
            });
        });
        const page = await context.newPage();
        const wakeLocks = () => page.evaluate(() => globalThis.__wakeLocks.size);
        const problems = [];
        page.on("pageerror", (error) => problems.push(String(error)));
        // The draft's plan is read some way into a draft, later in WebKit. A page replaced
        // (or a phone taken offline) with that read still on its way makes WebKit log an
        // error, so those steps first let it land.
        const planReads = new Set();
        let planMoved = Date.now();
        const planRead = (request, going) => {
            if (!request.url().includes("/api/v1/plans/")) return;
            planMoved = Date.now();
            if (going) planReads.add(request);
            else planReads.delete(request);
        };
        page.on("request", (request) => planRead(request, true));
        page.on("requestfinished", (request) => planRead(request, false));
        page.on("requestfailed", (request) => planRead(request, false));
        const planLanded = async () => {
            const from = Date.now();
            while (planReads.size > 0 || Date.now() - planMoved < 500) {
                if (Date.now() - from > WAIT) throw new Error("e2e: a plan read never ended");
                await page.waitForTimeout(50);
            }
        };
        // A page that follows a draft reads the plan once the clock is up, so "none on its
        // way" can come before that read has begun: such a page is asked for its own read.
        const nextPlanRead = () =>
            page.waitForEvent("requestfinished", {
                predicate: (request) => request.url().includes("/api/v1/plans/"),
                timeout: WAIT,
            });
        let wentOffline = false;
        let offline = false;
        page.on("console", (message) => {
            // The tries the stand-in refuses while the phone is offline are meant to fail.
            if (wentOffline && message.text().startsWith("WebSocket connection to ")) return;
            // So is a read still on its way when it drops (the draft's plan, in WebKit).
            if (offline && message.text().startsWith("Failed to load resource")) return;
            // A failed load's words don't say what failed: the address does.
            if (message.type() === "error") {
                problems.push(`${message.text()} ${message.location().url} after "${passed}"`);
            }
        });
        // The pictures' two servers answer with an empty drawing: nothing leaves the test.
        await page.route(/^https:\/\/(sleepercdn\.com|a\.espncdn\.com)\//, (route) =>
            route.fulfill({
                status: 200,
                contentType: "image/svg+xml",
                body: '<svg xmlns="http://www.w3.org/2000/svg"/>',
            }),
        );
        // The draft page reads a followed draft from Sleeper: answered here.
        await page.route(/^https:\/\/api\.sleeper\.app\//, (route) =>
            route.fulfill({
                status: 200,
                contentType: "application/json",
                headers: { "access-control-allow-origin": "*" },
                body: new URL(route.request().url()).pathname.endsWith("/draft/123")
                    ? JSON.stringify({ draft_id: "123", type: "snake", status: "drafting" })
                    : "[]",
            }),
        );
        // Every club of the recorded draft has a bye, so each row has its longest line.
        const byes = { BUF: 7, DET: 6, KC: 10, PHI: 9, SF: 14 };
        await page.route(/\/api\/v1\/nfl\/byes$/, (route) =>
            route.fulfill({ json: { season: "2027", byes } }),
        );
        const outside = [];
        page.on("request", (request) => {
            if (!request.url().startsWith(serverUrl)) outside.push(request.url());
        });

        // An ESPN draft the computer is following: listed once the key is typed, and
        // one tap from the advice, with the person's own team chosen.
        await page.goto(`${serverUrl}/`);
        await giveKey(page);
        await page.getByLabel("Access key").fill(TOKEN);
        const listed = page.getByRole("button", { name: /Work League/ });
        await listed.waitFor();
        check(
            (await fits(page)) && (await shortest(page, ".otd-espn button")) >= TOUCH,
            "the ESPN draft is listed on the phone and is thumb-sized",
        );
        if (process.env.OTC_SHOTS) {
            await page.screenshot({ path: join(process.env.OTC_SHOTS, "espn-list.png") });
        }
        await listed.tap();
        await page.getByLabel("Best pick now").waitFor();
        check(
            hellos.length === 1 &&
                hellos[0].path === `/api/v1/espn/feeds/${FEED}/channel` &&
                hellos[0].hello.slot === 2 &&
                hellos[0].hello.advice === true,
            "tapping it asks for that draft's advice for the person's team",
        );
        if (process.env.OTC_SHOTS) {
            await page.screenshot({ path: join(process.env.OTC_SHOTS, "espn-advice.png") });
        }
        hellos.length = 0;
        await page.evaluate(() => globalThis.localStorage.clear());

        // The form, and what it says about a draft that is not one.
        await planLanded();
        await page.goto(`${serverUrl}/`);
        await giveKey(page);
        const go = page.getByRole("button", { name: "Follow the draft" });
        await go.waitFor();
        check(hellos.length === 0, "it connects to nothing before it is asked");
        check((await wakeLocks()) === 0, "the screen may sleep while no draft is followed");
        await page.getByLabel("Draft link or number").fill("https://example.com/draft/nfl/1");
        await go.tap();
        await page.getByRole("alert").getByText("That is not a Sleeper draft.").waitFor();
        check(
            (await fits(page)) && (await shortest(page, "input, button")) >= TOUCH,
            "the form fits a phone and its fields are thumb-sized",
        );

        // A pasted link and the token: the board, then the team picker.
        await page
            .getByLabel("Draft link or number")
            .fill("https://sleeper.com/draft/nfl/123?ftue=1");
        await page.getByLabel("Access key").fill(TOKEN);
        await go.tap();
        await page.getByText("Which team is yours?").waitFor();
        check(
            hellos.length === 1 &&
                hellos[0].path === "/api/v1/sleeper/drafts/123/channel" &&
                JSON.stringify(hellos[0].hello) === JSON.stringify({ token: TOKEN, report: true }),
            "it asks its own server for the draft's board, with the token in the hello",
        );
        check(
            (await fits(page)) && (await shortest(page, ".otc-picker button")) >= TOUCH,
            "the team picker fits and is thumb-sized",
        );

        // Choose the second team (the recorded messages are for it).
        await page.locator(".otc-picker button").nth(1).tap();
        for (let waited = 0; hellos.length < 2 && waited < WAIT; waited += 50) {
            await page.waitForTimeout(50);
        }
        await page.locator(".otc-clock-head", { hasText: "You're on the clock" }).waitFor();
        await page.getByLabel("Best pick now").waitFor();
        const second = hellos.at(-1)?.hello;
        check(
            hellos.length === 2 &&
                second.slot === 2 &&
                second.advice === true &&
                second.token === TOKEN,
            "choosing a team asks for its predictions and advice",
        );
        check((await wakeLocks()) === 1, "the screen is kept on while the draft is followed");
        check(
            (await fits(page)) &&
                (await shortest(page, '[role="tab"], .otc-icon-btn, select')) >= TOUCH,
            "the advice fits and the tabs and buttons are thumb-sized",
        );
        check(await uncut(page), "every player's team and role line is shown whole");
        for (const [width, height] of [
            [320, 640],
            [1440, 900],
            [390, 844],
        ]) {
            await page.setViewportSize({ width, height });
            await page.locator(".otc-player-sub", { hasText: "Bye" }).first().waitFor();
            const look = async () => ({
                ...(await page.evaluate(() => ({
                    lines: [...document.querySelectorAll(".otc-player-sub")].filter((e) =>
                        e.textContent.includes("Bye"),
                    ).length,
                    ranks: document.querySelectorAll(".otc-rank").length,
                    cut: [...document.querySelectorAll(".otc-player-sub")]
                        .filter(
                            (e) =>
                                e.scrollWidth > e.clientWidth + 1 ||
                                e.scrollHeight > e.clientHeight + 1,
                        )
                        .map(
                            (e) =>
                                `${e.textContent} ${e.scrollWidth}x${e.scrollHeight} in ${e.clientWidth}x${e.clientHeight}`,
                        ),
                }))),
                fits: await fits(page),
            });
            const good = (said) =>
                said.lines > 0 && said.ranks === 0 && said.fits && said.cut.length === 0;
            // The panel lays itself out again a moment after the window changes size.
            let said = await look();
            for (let tries = 0; !good(said) && tries < 50; tries += 1) {
                await page.waitForTimeout(100);
                said = await look();
            }
            check(
                good(said),
                `at ${width} px the byes are shown whole and no rank is drawn (${
                    good(said) ? said.lines : JSON.stringify(said)
                })`,
            );
        }
        // A live mock (12-16) showed a role line cut off ("NYG · Could start ...") at
        // 390 wide. On a 360-wide phone it wraps instead.
        await page.setViewportSize({ width: 360, height: 780 });
        await page.evaluate(() => {
            // As laid out once the odds are known: with the "there at" column.
            const table = document.querySelector('.otc-table[data-cols^="options"]');
            table.dataset.cols = "options";
            table.querySelector(".otc-player-sub").textContent = "NYG · Could start at FLEX";
        });
        check(
            (await fits(page)) && (await uncut(page)),
            "on a 360-wide phone the advice fits and a long role line wraps, not cut off",
        );
        // On its side the header, clock, tabs and footer once left the advice a strip
        // under 90 px high. A phone wide enough has one row above the tabs instead
        // (sideways-draft.e2e.mjs); on the smallest the page scrolls as a whole.
        await page.setViewportSize({ width: 667, height: 375 });
        const strip = await page.evaluate(() => document.querySelector(".otc-body").clientHeight);
        check(
            (await fits(page)) && strip >= 240,
            `on a phone held sideways the advice has ${strip} px of height`,
        );
        await page.setViewportSize({ width: 568, height: 320 });
        const sideways = await page.evaluate(() => {
            const body = document.querySelector(".otc-body");
            return {
                whole: body.clientHeight >= body.scrollHeight - 1,
                scrolls: document.documentElement.scrollHeight > globalThis.innerHeight,
            };
        });
        check(
            (await fits(page)) && sideways.whole && sideways.scrolls,
            `on a small phone held sideways the advice is not boxed into a strip (${JSON.stringify(sideways)})`,
        );
        // The panel's pinned clock is there too, and focus is kept from under it.
        const pinned = await page.evaluate(() => ({
            sticky: globalThis.getComputedStyle(document.querySelector(".otc-clock")).position,
            padding: globalThis.getComputedStyle(document.documentElement).scrollPaddingTop,
        }));
        check(
            pinned.sticky === "sticky" && parseFloat(pinned.padding) >= 48,
            `held sideways the clock is pinned and the page keeps focus clear of it (${JSON.stringify(pinned)})`,
        );
        await page.setViewportSize({ width: 390, height: 844 });

        await page.getByRole("tab", { name: "Who lasts" }).tap();
        await page.getByRole("table", { name: "Chance each player is still available" }).waitFor();
        check(await fits(page), "the odds table fits");
        await page.getByRole("tab", { name: "Opponents" }).tap();
        await page.getByText("Team 1").first().waitFor();
        check(await fits(page), "the opponents fit");
        await page.getByRole("tab", { name: "Board" }).tap();
        const board = page.getByRole("region", { name: "Draft board" });
        await board.locator("td[data-pos]").first().waitFor();
        check(
            (await fits(page)) && (await shortest(page, '[role="tab"]')) >= TOUCH,
            "the draft board scrolls in its own box on a phone",
        );

        // The token is not in the page, nor in its address.
        const html = await page.content();
        check(!html.includes(TOKEN) && !page.url().includes(TOKEN), "the token is not shown");

        // Following put the draft in the address: opened again, the draft comes back by
        // itself, as the same team, and the key is still not in the address.
        await planLanded();
        const reloaded = nextPlanRead();
        await page.reload();
        await page.getByTestId("otc-panel").getByText("You're on the clock").waitFor();
        check(
            hellos.length === 3 &&
                hellos[2].hello.slot === hellos[1].hello.slot &&
                hellos[2].hello.slot !== undefined &&
                new URL(page.url()).searchParams.get("draft") === "123" &&
                !page.url().includes(TOKEN),
            "opened again, the draft is followed again as the same team",
        );
        await reloaded;
        // Back leaves the draft for the form, filled in, and connects to nothing.
        await planLanded();
        await page.goBack();
        await go.waitFor();
        check(
            (await page.getByLabel("Draft link or number").inputValue()) === "123" &&
                (await page.getByLabel("Access key").inputValue()) === TOKEN &&
                (await page.getByLabel("Access key").getAttribute("type")) === "password" &&
                hellos.length === 3,
            "Back goes to the form, filled in, and nothing connects by itself",
        );

        // A link that names the draft goes straight to it, for the remembered team.
        await planLanded();
        const linked = nextPlanRead();
        await page.goto(`${serverUrl}/?draft=123`);
        await page.locator(".otc-clock-head", { hasText: "You're on the clock" }).waitFor();
        check(
            hellos.length === 4 && hellos[3].hello.slot === 2 && hellos[3].hello.token === TOKEN,
            "a link that names the draft follows it at once, as the remembered team",
        );
        await linked;

        // The phone loses its network on the clock: the panel says so within 2 s, not
        // after the 15 s of silence, and says it again as "now" once it is back. The
        // clock is shown from the board, before the advice has arrived: wait for the
        // advice too, or there is nothing on the card to age.
        // And for the last board's advice: "Best pick now" is already up for the board before
        // it, and with the last board in but not its advice the card says "Your pick", which
        // is what a slow WebKit was cut off in the middle of (12-28).
        await page
            .getByText(/Round 2, pick 1/)
            .first()
            .waitFor();
        await page.getByLabel("Best pick now").waitFor();
        // WebKit's offline does not hold back a live connection, and the panel tries again
        // within a second: refused here too, or a slow runner looks once it is back.
        answers.refuseChannel = true;
        wentOffline = true;
        offline = true;
        await planLanded();
        await context.setOffline(true);
        const lost = Date.now();
        // The notice and the card read together, until both are right: read one after the
        // other, WebKit once had the notice up and the check still failed (12-28), with
        // nothing to say which half was wrong.
        let lostSeen;
        let right = false;
        while (!right && Date.now() - lost < 2000) {
            lostSeen = {
                notice: await page
                    .getByRole("alert")
                    .getByText(/Connection lost/)
                    .count(),
                asOf: await page.getByLabel(/^Best pick as of /).count(),
                now: await page.getByLabel("Best pick now").count(),
            };
            right = lostSeen.notice > 0 && lostSeen.asOf === 1 && lostSeen.now === 0;
        }
        const labels = right
            ? []
            : await page
                  .locator("section[aria-label]")
                  .evaluateAll((all) => all.map((one) => one.getAttribute("aria-label")));
        check(
            right,
            "when the phone goes offline the panel says so within 2 s and ages the advice" +
                (right ? "" : ` ${JSON.stringify({ ...lostSeen, labels })}`),
        );
        check(await fits(page), "the lost-connection notice fits a phone");
        if (process.env.OTC_SHOTS) {
            await page.screenshot({ path: join(process.env.OTC_SHOTS, "lost-connection.png") });
        }
        answers.refuseChannel = false;
        await context.setOffline(false);
        offline = false;
        await page.getByLabel("Best pick now").waitFor();
        check(true, "back online it reconnects at once and the advice is current again");

        // The stats page, with the key the dashboard remembered, fits a phone.
        await planLanded();
        await page.goto(`${serverUrl}/stats/index.html`);
        await page.getByText("By season, with and without pick odds").waitFor();
        check(
            (await fits(page)) && (await page.locator("svg.ots-chart").count()) === 8,
            "the stats page uses the remembered key, draws its charts and fits a phone",
        );
        // The strategies page too: one card per strategy and its chart.
        await planLanded();
        await page.goto(`${serverUrl}/strategies/index.html`);
        await page.getByText("Which draft strategies work?", { exact: true }).waitFor();
        // The chart (in a closed fold) comes with the numbers: later in WebKit than the title.
        await page.locator("svg.ots-chart").waitFor({ state: "attached" });
        const seen = {
            fits: await fits(page),
            charts: await page.locator("svg.ots-chart").count(),
            rows: await page.locator(".otg-row").count(),
            height: await page.evaluate(() => document.documentElement.scrollHeight),
        };
        check(
            seen.fits &&
                seen.charts === 1 &&
                seen.rows === strategies.strategies.length &&
                seen.height <= 2750, // the foot is whole here: a key, no sign-in
            `the strategies page uses the remembered key, shows every strategy, fits a phone and is short: ${JSON.stringify(seen)}`,
        );
        // The "How we tested" link opens at its section, which is drawn after the numbers.
        await planLanded();
        await page.goto(`${serverUrl}/stats/index.html#how-we-tested`);
        await page.locator("#how-we-tested").waitFor();
        await page.waitForFunction(() => {
            const top = document.getElementById("how-we-tested")?.getBoundingClientRect().top;
            return top !== undefined && top >= -5 && top < globalThis.innerHeight / 2;
        });
        check(
            await page.evaluate(() => document.activeElement?.id === "how-we-tested"),
            "the How we tested link scrolls to its section and moves focus there",
        );
        await planLanded();
        const last = nextPlanRead();
        await page.goto(`${serverUrl}/?draft=123`);
        await page.locator(".otc-clock-head", { hasText: "You're on the clock" }).waitFor();
        await last;

        // The settings button goes back to the form.
        await page.getByRole("button", { name: "Your drafts" }).tap();
        await go.waitFor();
        check(true, "the settings button goes back to the form");
        await page.waitForTimeout(100);
        check((await wakeLocks()) === 0, "back at the form, the screen may sleep again");

        // The privacy page names Sleeper's API and the two picture servers.
        const pictures = [
            "https://sleepercdn.com/",
            "https://a.espncdn.com/",
            "https://api.sleeper.app/",
        ];
        const strange = outside.filter((url) => !pictures.some((host) => url.startsWith(host)));
        check(
            strange.length === 0,
            `it asked nothing of any other site but Sleeper and player pictures (${strange.join(", ") || "none"})`,
        );
        await planLanded();
        check(problems.length === 0, `no errors in the page (${problems.join("; ") || "none"})`);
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
