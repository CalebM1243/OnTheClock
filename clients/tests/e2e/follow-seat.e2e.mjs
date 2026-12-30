// A Sleeper league chosen on the League page's own chooser, then "Follow this league's
// draft": the panel opens on the person's own team, with no "Which team is yours?"
// (#1067). On a phone and a laptop in a real Chromium.
//
//   npm run build:dashboard && node tests/e2e/follow-seat.e2e.mjs
//
// Nothing reaches the internet. The dashboard's files are served from dist/dashboard
// under /app/ as the backend does; the stand-in server answers the draft's channel; the
// league endpoints are answered here, and the username is only ever sent to them.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check } from "./audit.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const TOKEN = "e2e-token-0123456789";
const LEAGUE = "1180208371531350016";
const DRAFT = "9001";
const USER = "someone";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** Wait (at most WAIT) for the panel to ask for the advice of `seat`. */
async function helloFor(page, hellos, seat) {
    for (let waited = 0; waited < WAIT; waited += 50) {
        if (hellos.some((h) => h.hello.slot === seat)) return;
        await page.waitForTimeout(50);
    }
}

/** One run: choose the league, follow its draft, and look at the panel. */
async function run(browser, serverUrl, hellos, device, label, seat) {
    let named = seat;
    const context = await browser.newContext(device);
    context.setDefaultTimeout(WAIT);
    const page = await context.newPage();
    const problems = [];
    const formatAsks = [];
    page.on("pageerror", (error) => problems.push(String(error)));
    // The dashboard is served at /app/ by the backend; the stand-in serves it at /.
    await page.route("**/app/**", (route) => {
        const url = new URL(route.request().url());
        let path = url.pathname.replace(/^\/app/, "") || "/";
        if (path.endsWith("/") && path !== "/") path += "index.html";
        return route.continue({ url: `${url.origin}${path}${url.search}` });
    });
    await page.route(/\/api\/v1\/sleeper\/(users|leagues)\//, (route) => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith("/api/v1/sleeper/users/")) {
            return json(route, [
                { leagueId: LEAGUE, name: "Office League", teams: 12, guillotine: false },
            ]);
        }
        if (url.pathname.endsWith("/format")) {
            formatAsks.push(url.search);
            const base = {
                guillotine: false,
                name: "Office League",
                status: "pre_draft",
                draftId: DRAFT,
            };
            const wanted = url.searchParams.get("user") === USER;
            return json(route, wanted && named !== null ? { ...base, draftSlot: named } : base);
        }
        return json(route, { detail: "Not in this test." }, 404);
    });
    await page.addInitScript((token) => {
        // The key the League page keeps; signing in is not what this test is about.
        if (globalThis.localStorage.getItem("ontheclock.dashboard.v1") === null) {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token, draftId: null, slots: {} }),
            );
        }
    }, TOKEN);
    await page.goto(`${serverUrl}/app/league/`);
    await page.getByLabel("Your Sleeper username").fill(USER);
    await page.getByRole("button", { name: "Find my leagues" }).click();
    // The person's only league opens by itself.
    // The row about the draft opens the Draft page, which opens the league's draft (#3152).
    await page
        .getByRole("link", { name: /pick|drafted/i })
        .first()
        .click();
    const follow = page.getByRole("button", { name: "Open the draft" });
    await follow.waitFor();
    hellos.length = 0;
    await follow.click();
    await page.waitForURL(/\/app\/\?draft=9001/);
    check(!page.url().includes(USER), `${label}: the username is not in the page's address`);
    await page.getByTestId("otc-panel").waitFor();
    if (seat !== null) {
        await page
            .locator(".otc-clock-head", { hasText: "You're on the clock" })
            .waitFor()
            .catch(async (e) => {
                console.log(
                    JSON.stringify(hellos.map((h) => h.hello)),
                    (await page.locator("body").innerText()).slice(0, 600),
                );
                throw e;
            });
        await page.getByLabel("Best pick now").waitFor();
        // The stand-in answers any hello, so advice can be on screen before the seat's own.
        await helloFor(page, hellos, seat);
        check(
            hellos.some((h) => h.hello.slot === seat),
            `${label}: the panel asks for the advice of seat ${seat}`,
        );
        check(
            (await page.getByText("Which team is yours?").count()) === 0,
            `${label}: it never asks which team is yours`,
        );
    } else {
        await page.getByText("Which team is yours?").waitFor();
        check(true, `${label}: with no seat known it asks as before`);
    }
    check(
        formatAsks.some((search) => search.includes(`user=${USER}`)),
        `${label}: the username goes to our own server`,
    );
    if (seat !== null) {
        // The commissioner shuffles the order; the draft is opened again later.
        named = seat === 1 ? 2 : 1; // the stand-in draft has two teams
        hellos.length = 0;
        await page.goto(`${serverUrl}/app/?draft=${DRAFT}`);
        await page
            .getByText(`Your draft spot changed from ${seat} to ${named} in Sleeper.`)
            .waitFor();
        await helloFor(page, hellos, named);
        check(
            hellos.some((h) => h.hello.slot === named),
            `${label}: after a reshuffle the panel moves to the new seat and says so`,
        );
    }
    check(problems.length === 0, `${label}: no page errors ${problems.join(" | ")}`);
    await context.close();
}

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const { server, hellos } = standInServer(recorded, { staticDir: dashboard });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({
        headless: true,
        ...(executablePath ? { executablePath } : {}),
    });
    try {
        for (const [label, device] of [
            ["phone", PHONE],
            ["laptop", DESKTOP],
        ]) {
            await run(browser, serverUrl, hellos, device, `${label}, seat set`, 2);
            await run(browser, serverUrl, hellos, device, `${label}, no seat`, null);
        }
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
}

main().catch((error) => {
    console.error(error);
    process.exit(1);
});
