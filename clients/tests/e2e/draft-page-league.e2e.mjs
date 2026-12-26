// The Draft page before draft night (issue #1128), in Chromium at 390 px: with a Sleeper
// league chosen and the Board never opened it claims no date and counts nothing, and the
// ESPN note sits under the link box; with an ESPN league that was read it names no install
// link; with no league the page is as it was.
//
//   npm run build:dashboard && node tests/e2e/draft-page-league.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, layoutProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const DRAFT = Date.UTC(2027, 7, 28, 0, 0);
const NOW = "2027-08-11T15:00:00Z";
const setup = (source) =>
    JSON.stringify({ source, platform: source.kind, teams: 12, slot: 5, scoring: "half" });
const read = JSON.stringify({
    facts: { "espn:111": { dateMs: DRAFT, readAt: Date.UTC(2027, 7, 11, 14), drafted: false } },
});

async function visit(browser, base, store) {
    const context = await browser.newContext({
        ...PHONE,
        timezoneId: "America/Chicago",
        locale: "en-US",
    });
    const page = await context.newPage();
    await page.clock.setFixedTime(new Date(NOW));
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        return route.fulfill({ json: [] });
    });
    await page.addInitScript((saved) => {
        for (const [key, value] of Object.entries(saved))
            globalThis.localStorage.setItem(key, value);
    }, store);
    await page.goto(`${base}/`, { waitUntil: "load" });
    await page.locator(".otd-setup").waitFor({ timeout: WAIT });
    return { context, page };
}

const form = (page) => page.locator(".otd-setup").innerText();
const top = (page, selector) =>
    page
        .locator(selector)
        .first()
        .evaluate((e) => Math.round(e.getBoundingClientRect().top));

/** Signed out (Google on): the server turns every league read away with a 401. */
async function signedOut(browser, base, query = "") {
    const context = await browser.newContext({ ...PHONE, locale: "en-US" });
    const page = await context.newPage();
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) =>
        route.fulfill({ status: 401, json: { detail: "no" } }),
    );
    // Someone this browser saw signed in before (a stranger gets the front page instead).
    // Coming back with `?paste=` needs no such note.
    if (query === "")
        await page.addInitScript(() =>
            globalThis.localStorage.setItem("ontheclock.front.signedin.v1", "1"),
        );
    await page.goto(`${base}/${query}`, { waitUntil: "load" });
    await page.locator(".otd-setup").waitFor({ timeout: WAIT });
    return { context, page };
}

/** Saved key and one Sleeper league: its draft button, with the page's colours measured. */
async function ownLeague(browser, base, saved) {
    const context = await browser.newContext({ ...PHONE, locale: "en-US" });
    const page = await context.newPage();
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) => route.fulfill({ json: { feeds: [] } }));
    await page.route("**/api/v1/sleeper/leagues/**", (route) =>
        route.fulfill({ json: { status: "pre_draft", draftId: "777", name: "Office" } }),
    );
    await page.addInitScript((kept) => {
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
    }, saved);
    await page.goto(`${base}/`, { waitUntil: "load" });
    await page.locator(".otd-setup").waitFor({ timeout: WAIT });
    return { context, page };
}
/** The button's own color: read after its fade, which starts from amber when a league arrives. */
const background = (page, selector) =>
    page
        .locator(selector)
        .first()
        .evaluate(async (e) => {
            const style = globalThis.getComputedStyle(e);
            void style.backgroundColor; // brings the page's styles up to date, so a due fade starts
            await Promise.allSettled(e.getAnimations().map((fade) => fade.finished));
            return style.backgroundColor;
        });

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    // Sleeper league chosen, the Board never opened.
    const sleeper = await visit(browser, base, {
        "ontheclock.setup.v1": setup({ kind: "sleeper", id: "9" }),
        "ontheclock.dashboard.v1": JSON.stringify({
            token: "k".repeat(24),
            draftId: null,
            slots: {},
        }),
    });
    await sleeper.page.locator(".ots-ready-line").waitFor({ timeout: WAIT });
    const said = await form(sleeper.page);
    check(!/No date set/.test(said), "Sleeper, never read: no false 'no date'", said);
    check(!/things? left/.test(said), "Sleeper, never read: nothing is counted", said);
    check(
        /Get ready for your draft/.test(said),
        "Sleeper, never read: the line leads to the Board",
    );
    await sleeper.page.locator(".otd-espn").waitFor({ timeout: WAIT });
    const box = await top(sleeper.page, "input[name=draft]");
    const espn = await top(sleeper.page, ".otd-espn");
    check(espn > box, `Sleeper: the ESPN note (${espn}) is under the link box (${box})`);
    check(
        (await layoutProblems(sleeper.page, ".otd-setup", PHONE.viewport.width)).length === 0,
        "Sleeper: nothing wider than the screen",
    );
    await sleeper.context.close();

    // ESPN league that was read: no install link.
    const read_ = await visit(browser, base, {
        "ontheclock.setup.v1": setup({ kind: "espn", id: "111", name: "Sunday League" }),
        "ontheclock.ready.v1": read,
        "ontheclock.dashboard.v1": JSON.stringify({
            token: "k".repeat(24),
            draftId: null,
            slots: {},
        }),
    });
    await read_.page.locator(".otd-espn").waitFor({ timeout: WAIT });
    await read_.page.waitForTimeout(300);
    const espnSaid = await form(read_.page);
    check(
        /Your ESPN draft appears here when you open the draft room/.test(espnSaid),
        "ESPN read: says where the draft appears",
        espnSaid,
    );
    check(!/Get the extension/.test(espnSaid), "ESPN read: no install link", espnSaid);
    await read_.context.close();

    // No league: as it was, with the install link.
    const none = await visit(browser, base, {
        "ontheclock.dashboard.v1": JSON.stringify({
            token: "k".repeat(24),
            draftId: null,
            slots: {},
        }),
    });
    await none.page.locator(".otd-espn").waitFor({ timeout: WAIT });
    check(/Get the extension/.test(await form(none.page)), "No league: the install link stays");
    check(!(await none.page.locator(".ots-ready-line").count()), "No league: no Get ready line");
    await none.context.close();
    // Saved key and one league: one amber button, the sign-in at the foot.
    const keyed = JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} });
    const choice = JSON.stringify({ leagueId: "1180208371531350016", username: "me_user" });
    const own = await ownLeague(browser, base, {
        "ontheclock.dashboard.v1": keyed,
        "ontheclock.league.v1": choice,
    });
    await own.page.locator(".otd-follow-league").waitFor({ timeout: WAIT });
    // The Follow button fades from amber to plain when the link box's button appears.
    await own.page.evaluate(async () => {
        const submit = globalThis.document.querySelector("button[type=submit]");
        void globalThis.getComputedStyle(submit).backgroundColor; // starts the fade, if due
        // A hidden button's fade may never end: a fade is over well within a second.
        const faded = Promise.all(submit.getAnimations().map((fade) => fade.finished));
        await Promise.race([faded, new Promise((done) => setTimeout(done, 1000))]);
    });
    const amber = await background(own.page, ".otd-follow-league");
    const plain = await background(own.page, "button[type=submit]");
    check(amber !== plain, "saved key and a league: the link box's button is not amber", plain);
    check(
        (await own.page.locator(".otd-who-foot").count()) === 1,
        "saved key: sign-in at the foot",
    );
    const footTop = await top(own.page, ".otd-who-foot");
    const submitTop = await top(own.page, ".otd-other");
    check(footTop > submitTop, "saved key: the sign-in is below the Follow button");
    check(
        (await layoutProblems(own.page, ".otd-setup", PHONE.viewport.width)).length === 0,
        "saved key and a league: nothing wider than the screen",
    );
    await own.context.close();
    // Saved key, no league: the button stays amber.
    const bare = await ownLeague(browser, base, { "ontheclock.dashboard.v1": keyed });
    const bareButton = await background(bare.page, "button[type=submit]");
    check(bareButton === amber, "saved key, no league: Follow the draft stays amber", bareButton);
    await bare.context.close();
    // Signed out: a good league link is not called bad, it stays, and sign-in carries it back.
    const LEAGUE = "1180208371531350016";
    const out = await signedOut(browser, base);
    await out.page.locator("input[name=draft]").fill(`https://sleeper.com/leagues/${LEAGUE}`);
    await out.page.getByRole("button", { name: "Follow the draft" }).click();
    const alert = await out.page.getByRole("alert").innerText();
    check(/Sign in first, then follow the draft/.test(alert), "signed out: asks to sign in", alert);
    check(
        (await out.page.locator("input[name=draft]").inputValue()).includes(LEAGUE),
        "signed out: the pasted link is still in the box",
    );
    const href = await out.page.getByRole("link", { name: /Google/ }).getAttribute("href");
    check(
        href === `/auth/google/start?next=${encodeURIComponent(`/app/?paste=${LEAGUE}`)}`,
        "signed out: sign-in comes back with the league",
        href,
    );
    await out.context.close();
    // Back from sign-in: the number is in the box, and nothing is followed.
    const back = await signedOut(browser, base, `?paste=${LEAGUE}`);
    check(
        (await back.page.locator("input[name=draft]").inputValue()) === LEAGUE,
        "back from sign-in: the league is in the box",
    );
    await back.context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
