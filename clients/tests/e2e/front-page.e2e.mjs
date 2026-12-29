// The front page a stranger sees at /app/, in a real Chromium on a phone (390 px) and a
// laptop, served by the stand-in server as the backend would serve it: a stranger, an
// invited one, a full server, someone signed in, someone with a key saved, and a link to a
// draft. The last four must see exactly the draft page of before.
//
//   npm run build:dashboard && node tests/e2e/front-page.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes whatever happens.
/* global localStorage, sessionStorage */
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
/* global performance */

import { chromium } from "playwright-core";

import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const WAIT = 15_000;
const SENTENCE = /Live draft help is the specialty/;
/** What the live-draft code is bundled as: it must not reach a stranger. */
const DRAFT_CODE = /LivePanel|boot-app/;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

/** A server with the stand-in's static files and `me` as its answer to /auth/me. */
async function serverWith(me) {
    // askSleeper: the front page is served at the draft page's address, with its policy.
    const { server } = standInServer([], { staticDir: dashboard, me, askSleeper: true });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    return { server, url: `http://127.0.0.1:${server.address().port}` };
}

/** Whether `locator`'s box is inside the window, down to `limit` px from the top. */
async function within(page, locator, limit) {
    const box = await locator.boundingBox();
    return box !== null && box.y >= 0 && box.y + box.height <= limit;
}

async function noSideways(page) {
    return page.evaluate(
        () => document.scrollingElement.scrollWidth <= document.documentElement.clientWidth,
    );
}

/** A made-up Sleeper for "See your own league first": four teams, three finished weeks. */
const SLEEPER = "https://api.sleeper.app/v1";
const ME = "111111111111111111";
const LEAGUE = "222222222222222222";
const week = (scores) =>
    scores.map((points, at) => ({
        roster_id: at + 1,
        matchup_id: at < 2 ? 1 : 2,
        points,
        starters: ["4046", "BUF"],
        starters_points: [points - 5, 5],
    }));
const SLEEPER_ANSWERS = {
    "/user/me_myself": { user_id: ME, display_name: "me_myself" },
    "/state/nfl": { season: "2026", league_season: "2026", previous_season: "2025", week: 4 },
    [`/user/${ME}/leagues/nfl/2026`]: [
        {
            league_id: LEAGUE,
            name: "A League With A Very Long Name To Fit On A Phone",
            season: "2026",
            status: "in_season",
            total_rosters: 4,
            settings: { playoff_week_start: 15, last_scored_leg: 3 },
            roster_positions: ["QB", "DEF", "BN"],
        },
    ],
    [`/league/${LEAGUE}/rosters`]: [
        [2, 1, 350, 380],
        [1, 2, 300, 340],
        [2, 1, 290, 300],
        [1, 2, 200, 230],
    ].map(([wins, losses, fpts, ppts], at) => ({
        roster_id: at + 1,
        owner_id: at === 0 ? ME : `99999999999999999${at}`,
        settings: { wins, losses, ties: 0, fpts, ppts },
    })),
    [`/league/${LEAGUE}/users`]: [
        { user_id: ME, display_name: "me_myself", avatar: "abc123" },
        { user_id: "999999999999999991", display_name: "second" },
    ],
    [`/league/${LEAGUE}/matchups/1`]: week([120, 100, 90, 80]),
    [`/league/${LEAGUE}/matchups/2`]: week([110, 120, 100, 60]),
    [`/league/${LEAGUE}/matchups/3`]: week([120, 80, 100, 60]),
    [`/league/${LEAGUE}/matchups/4`]: week([30, 20, 0, 0]),
};
const ONE_PIXEL = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
    "base64",
);

/** A stranger types a Sleeper username on the front page and sees their own league, read by
 * the browser from Sleeper alone. Sleeper is played by the answers above. */
/** Sleeper and its picture server, played by the answers above, for a page or a context. */
async function playSleeper(target) {
    await target.route(`${SLEEPER}/**`, (route) => {
        const answer = SLEEPER_ANSWERS[route.request().url().slice(SLEEPER.length)];
        return route.fulfill({
            contentType: "application/json",
            headers: { "access-control-allow-origin": "*" },
            body: JSON.stringify(answer ?? null),
        });
    });
    await target.route("https://sleepercdn.com/**", (route) =>
        route.fulfill({ contentType: "image/png", body: ONE_PIXEL }),
    );
}

/** On a slow connection the page can be read and typed in before its code is here: what was
 * typed stays, and what was pressed is done once it can be. */
async function beforeItsCode(browser, base) {
    const context = await browser.newContext({
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
        serviceWorkers: "block",
    });
    context.setDefaultTimeout(WAIT);
    await playSleeper(context);
    let arrive;
    const here = new Promise((done) => (arrive = done));
    await context.route("**/assets/*.js", async (route) => {
        await here;
        await route.continue();
    });
    const page = await context.newPage();
    await page.goto(`${base}/`, { waitUntil: "commit" });
    const field = page.locator("[data-boot] #otf-peek-name");
    await field.fill("me_myself");
    // The guard, a small file of its own, is what hears the press.
    await page.waitForFunction(() =>
        performance.getEntriesByType("resource").some((r) => r.name.endsWith("boot-guard.js")),
    );
    await page.locator("[data-boot] .otf-peek-row button").tap();
    await page.locator("[data-boot] button[data-pressed]").waitFor();
    arrive();
    await page.locator(".otp footer").waitFor();
    check(
        (await page.locator("#otf-peek-name").inputValue()) === "me_myself",
        "a name typed and sent before the page's code came is kept, and its league shown",
    );
    await context.close();
}

/** Waits until the page has asked for nothing for half a second, so what the league's own
 * drawing still loads is not counted against whatever is tapped next. */
async function quiet({ page, requests }) {
    const end = Date.now() + WAIT;
    let seen = -1;
    while (seen !== requests.length) {
        if (Date.now() > end) throw new Error("e2e: the page never stopped asking for things");
        seen = requests.length;
        await page.waitForTimeout(500);
    }
}

async function seeYourLeague(run) {
    const { page, url } = run;
    await playSleeper(page);
    const before = run.requests.length;
    await page.getByLabel("See your own league first").fill("me_myself");
    await page.getByRole("button", { name: "See my league" }).tap();
    await page.getByText("1st of 4").waitFor();
    await page.getByRole("heading", { name: "Your season so far" }).waitFor();
    await page.getByText("350.0 points, the most in the league.").waitFor();
    await page.getByRole("region", { name: "Week 4" }).getByText("30.0").waitFor();
    check(true, "a Sleeper username draws the visitor's own league on the front page");
    const asked = run.requests.slice(before);
    check(
        asked.every(
            (one) =>
                one.startsWith(`${SLEEPER}/`) ||
                one.startsWith("https://sleepercdn.com/") ||
                (one.startsWith(`${url}/assets/`) && !DRAFT_CODE.test(one)),
        ),
        `it asked only Sleeper and for its own code, never our server (${asked.join(" ")})`,
    );
    check(await noSideways(page), "the card fits a phone, long league name and all");
    check(
        await page
            .locator(".otp footer")
            .getByRole("link", { name: /Sign in with Google/ })
            .isVisible(),
        "the card ends with the way in",
    );
    check(
        (await page.evaluate(() => localStorage.getItem("ontheclock.front.peek.v1"))) ===
            "me_myself",
        "the name is kept on the device for after sign-in",
    );
    await page.reload();
    await page.getByRole("heading", { level: 1 }).waitFor();
    check(
        (await page.getByLabel("See your own league first").inputValue()) === "me_myself",
        "a visitor who looked is still a stranger next time, with their name in the box",
    );
    check(
        await page.evaluate(() => !document.documentElement.hasAttribute("data-known")),
        "and is not marked as known, so nothing of the app is fetched ahead for them",
    );
    // Sharing: the link is this page's own address with the name and league after the #,
    // and opening it shows that league at once.
    await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
    await page.getByRole("button", { name: "See my league" }).tap();
    await page.getByText("1st of 4").waitFor();
    await quiet(run);
    const beforeShare = run.requests.length;
    await page.getByRole("button", { name: "Share with your league" }).tap();
    await page.getByText(/^Link copied\./).waitFor();
    const link = `${url}/#peek=me_myself&league=${LEAGUE}`;
    check(
        (await page.evaluate(() => globalThis.navigator.clipboard.readText())) === link &&
            page.url() === link &&
            run.requests.length === beforeShare,
        `Share copies a link to this league and asks nobody (${run.requests.slice(beforeShare).join(" ")})`,
    );
    await page.reload();
    await page.getByText("1st of 4").waitFor();
    check(true, "the shared link opens that league at once");
    await page.evaluate(() => history.replaceState(null, "", globalThis.location.pathname));
    await page.reload();
    await page.getByRole("heading", { level: 1 }).waitFor();
    run.outside.length = 0;
}

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({
        headless: true,
        ...(executablePath ? { executablePath } : {}),
    });
    const servers = [];
    try {
        const open = async (me, context, path = "/") => {
            const { server, url } = await serverWith(me);
            servers.push(server);
            const page = await context.newPage();
            const problems = [];
            const requests = [];
            const outside = [];
            page.on("pageerror", (error) => problems.push(String(error)));
            page.on("console", (message) => {
                if (message.type() === "error") problems.push(message.text());
            });
            page.on("request", (request) => {
                requests.push(request.url());
                if (!request.url().startsWith(url)) outside.push(request.url());
            });
            await page.goto(`${url}${path}`);
            return { page, problems, requests, outside, url };
        };
        const phone = await browser.newContext({
            viewport: { width: 390, height: 667 },
            deviceScaleFactor: 1,
            isMobile: true,
            hasTouch: true,
        });
        const laptop = await browser.newContext({ viewport: { width: 1280, height: 800 } });
        phone.setDefaultTimeout(WAIT);
        laptop.setDefaultTimeout(WAIT);

        // A stranger on a phone, on the smallest screen we design for (390 x 667).
        const invited = { signedIn: false, google: true, signup: "invite" };
        let run = await open(invited, phone);
        const { page } = run;
        const heading = page.getByRole("heading", { level: 1 });
        await heading.waitFor();
        const button = page.getByRole("link", { name: /Sign in with Google/ }).first();
        await page.getByText("Use the Google account you were invited with.").first().waitFor();
        check(
            (await page.title()) === "Handcuff: Fantasy Football Helper",
            "the page is titled for the front page",
        );
        const box = page.getByLabel("See your own league first");
        check(
            (await within(page, page.getByText(SENTENCE), 667)) &&
                (await within(page, box, 667)) &&
                (await within(page, button, 667)),
            "at 390 x 667 the sentence, the username box and the sign-in button are visible without scrolling",
        );
        check(
            (await box.boundingBox()).y < (await button.boundingBox()).y,
            "seeing your own league comes before signing in",
        );
        check(
            await within(page, page.getByText(/^Free\. No ads, no betting offers, no card\./), 667),
            "so is the line that it is free, with no ads, betting offers or card",
        );
        const picture = page.getByRole("img", { name: /The Handcuff panel in a draft/ });
        await picture.waitFor();
        const pictureBox = await picture.boundingBox();
        check(
            pictureBox !== null && pictureBox.y < 667,
            "the picture of the panel starts inside the first screen",
        );
        await page.setViewportSize({ width: 390, height: 844 });
        check(
            (await within(page, page.getByText(SENTENCE), 844)) &&
                (await within(page, button, 844)) &&
                (await picture.boundingBox()).y + 200 < 844,
            "at 390 x 844 the sentence, the sign-in button and the top of the picture show",
        );
        await page.waitForFunction(() => document.querySelector(".otf-picture")?.complete);
        check(
            await page.evaluate(() => document.querySelector(".otf-picture").naturalWidth > 0),
            "the picture loaded",
        );
        check(await noSideways(page), "the front page fits a phone");
        await page.getByText(/needs the Chrome extension on a computer once/).waitFor();
        check(true, "a phone is told ESPN leagues need the extension on a computer once");
        check(
            (await page.getByText("Works with Sleeper and ESPN").count()) === 1 &&
                (await page.getByText(/never picks for you/).count()) === 1 &&
                (await page.getByText(/No ads, no betting offers, no card/).count()) === 1 &&
                (await page.getByText(/isn't made by Sleeper, ESPN or the NFL/).count()) === 1,
            "it says it works with Sleeper and ESPN, only reads, is free and is not theirs",
        );
        for (const [name, href] of [
            ["Guide", "/app/guide/"],
            ["Privacy", "/app/privacy/"],
            ["Terms", "/app/terms/"],
            ["Contact", "/app/privacy/#contact"],
        ]) {
            check(
                (await page
                    .locator("footer.ot-sitefoot")
                    .getByRole("link", { name, exact: true })
                    .getAttribute("href")) === href,
                `the ${name} link is there`,
            );
        }
        check(
            run.requests.every((url) => !DRAFT_CODE.test(url)),
            "a stranger downloads none of the live-draft code",
        );
        check(
            run.requests.some((url) => url.endsWith("front-panel.jpg")),
            "it fetched the panel picture",
        );
        check(run.outside.length === 0, "nothing outside the server was asked for");
        check(run.problems.length === 0, `no page errors (${run.problems.join("; ")})`);
        await seeYourLeague(run);
        check(
            (await page.getByLabel("Access key").isVisible()) === false,
            "the access key box is folded away",
        );
        await page.getByText("I have an access key").tap();
        await page.getByLabel("Access key").waitFor();
        check(await page.getByLabel("Access key").isVisible(), "I have an access key opens it");
        await page.getByLabel("Access key").fill("otc_phone_key_0123456789");
        await page.getByRole("button", { name: "Use this key" }).tap();
        await page.waitForURL(/\/league\//);
        check(true, "a key leads to the League page, as Google's sign-in does");
        await page.goto(`${run.url}/`);
        await page.getByRole("button", { name: "Follow the draft" }).waitFor();
        check(
            (await page.title()) === "Handcuff" &&
                (await page.getByLabel("Access key").inputValue()) === "otc_phone_key_0123456789",
            "with the key saved, this address is the draft page, with its own title",
        );
        await page.reload();
        await page.getByRole("button", { name: "Follow the draft" }).waitFor();
        check(true, "with a key saved, the next visit opens the draft page, not the front page");
        await page.context().close();

        await beforeItsCode(browser, run.url);

        // Sent from the League page's "See your league without one": the name typed there is
        // saved, which alone would open the draft page; the link still gets the front page,
        // with the league already showing.
        const sent = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        sent.setDefaultTimeout(WAIT);
        await sent.addInitScript(() =>
            localStorage.setItem("ontheclock.league.sleeperUser", "me_myself"),
        );
        await playSleeper(sent);
        run = await open(
            { signedIn: false, google: false, signup: "invite" },
            sent,
            "/#peek=me_myself",
        );
        await run.page.getByText("1st of 4").waitFor();
        check(
            (await run.page.getByLabel("See your own league first").inputValue()) === "me_myself" &&
                run.requests.every((url) => !DRAFT_CODE.test(url)),
            "a link from the League page opens the front page with that league showing, and none of the draft page's code",
        );
        check(run.problems.length === 0, `no page errors there (${run.problems.join("; ")})`);
        await sent.close();

        // The words follow the server's sign-up setting.
        const phone2 = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        phone2.setDefaultTimeout(WAIT);
        run = await open({ signedIn: false, google: true, signup: "open" }, phone2);
        await run.page
            .getByRole("link", { name: "Sign in with Google", exact: true })
            .first()
            .waitFor();
        await run.page.getByText("No invite needed.").first().waitFor();
        check(true, "open sign-up: the button and a free, no-invite line");
        check(
            (await run.page
                .getByRole("link", { name: "Sign in with Google", exact: true })
                .first()
                .getAttribute("href")) === "/auth/google/start?next=%2Fapp%2Fleague%2F",
            "the button starts Google sign-in and comes back to the app",
        );

        // A link with a tag (issue #1160): the sign-in link carries it, nothing is stored.
        const kept = () =>
            run.page.evaluate(() => [
                Object.entries(localStorage),
                // How far down the page was, and its path without the address's `?` part.
                Object.entries(sessionStorage).filter(([key]) => key !== "ontheclock.place"),
                document.cookie,
            ]);
        const withoutTag = JSON.stringify(await kept());
        await run.page.goto(`${run.url}/?from=Reddit`);
        const tagged = run.page.getByRole("link", { name: "Sign in with Google", exact: true });
        await tagged.first().waitFor();
        check(
            (await tagged.first().getAttribute("href")) ===
                "/auth/google/start?next=%2Fapp%2Fleague%2F&from=reddit",
            "a link's tag goes on the sign-in link",
        );
        check(JSON.stringify(await kept()) === withoutTag, "the tag is not stored in the browser");
        const place = await run.page.evaluate(() => sessionStorage.getItem("ontheclock.place"));
        check(!/reddit/i.test(place ?? ""), "nor in the place kept for a reload");
        await phone2.close();

        // The words don't jump when the server's answer arrives late: before it, the button
        // is plain and nothing is said about invites; after it, nothing has moved.
        const slow = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        slow.setDefaultTimeout(WAIT);
        await slow.route("**/auth/me", async (route) => {
            await new Promise((done) => setTimeout(done, 1200));
            await route.continue();
        });
        run = await open({ signedIn: false, google: true, signup: "open" }, slow);
        const late = run.page.getByRole("link", { name: "Sign in with Google" }).first();
        await late.waitFor();
        const before = await late.boundingBox();
        const below = run.page.locator(".otf-picture");
        const picBefore = await below.boundingBox();
        check(
            !/invite/i.test(await run.page.locator("body").innerText()),
            "before the server answers, no word about invites",
        );
        await run.page.getByText("No invite needed.").first().waitFor();
        const after = await late.boundingBox();
        const picAfter = await below.boundingBox();
        check(
            before !== null &&
                after !== null &&
                before.y === after.y &&
                before.height === after.height &&
                picBefore?.y === picAfter?.y,
            `nothing moved when the answer came (button ${before?.y} -> ${after?.y}, picture ${picBefore?.y} -> ${picAfter?.y})`,
        );
        await slow.close();

        // The six pictures of the app's own pages: the dark ones in a dark look, the light
        // ones in a light one, never both, and they load lazily.
        for (const scheme of ["dark", "light"]) {
            const look = await browser.newContext({
                viewport: { width: 390, height: 844 },
                isMobile: true,
                hasTouch: true,
                colorScheme: scheme,
            });
            look.setDefaultTimeout(WAIT);
            run = await open({ signedIn: false, google: true, signup: "open" }, look);
            await run.page.getByRole("heading", { level: 1 }).waitFor();
            const shown = await run.page
                .locator(".otf-show-picture img")
                .evaluateAll((imgs) =>
                    imgs
                        .filter((img) => img.getBoundingClientRect().width > 0)
                        .map((img) => img.className),
                );
            check(
                shown.length === 6 && shown.every((name) => name === `otf-shot-${scheme}`),
                `${scheme} look: the six pictures of the app are the ${scheme} ones`,
            );
            await look.close();
        }

        // A laptop: the picture ends above the results band, and nothing covers it.
        for (const width of [1440, 1366, 1280, 1024, 1000, 920]) {
            const wide = await browser.newContext({ viewport: { width, height: 900 } });
            wide.setDefaultTimeout(WAIT);
            run = await open(
                { signedIn: false, google: true, signup: "open", frontResults: true },
                wide,
            );
            await run.page.getByRole("heading", { level: 1 }).waitFor();
            await run.page.waitForLoadState("networkidle");
            const cards = await run.page
                .locator(".otf-show")
                .evaluateAll((all) =>
                    all.map((card) => Math.round(card.getBoundingClientRect().y)),
                );
            check(
                cards.length === 6 && [0, 2, 4].every((n) => cards[n] === cards[n + 1]),
                `at ${width} px the six feature cards stand two to a row (${cards.join(" ")})`,
            );
            const picture2 = await run.page.locator(".otf-picture").boundingBox();
            const band = await run.page.locator(".otf-result").boundingBox();
            check(
                picture2 !== null && band !== null && picture2.y + picture2.height <= band.y,
                `at ${width} px the picture ends (${Math.round((picture2?.y ?? 0) + (picture2?.height ?? 0))}) above the results band (${Math.round(band?.y ?? 0)})`,
            );
            // With the results on, the results card and the cards section are as wide as the
            // page's content, and nothing scrolls sideways.
            const measured = await run.page.evaluate(() => {
                const page = document.querySelector(".otf");
                const style = page ? globalThis.getComputedStyle(page) : null;
                const inner =
                    page && style
                        ? page.getBoundingClientRect().width -
                          parseFloat(style.paddingLeft) -
                          parseFloat(style.paddingRight)
                        : 0;
                const widthOf = (selector) =>
                    document.querySelector(selector)?.getBoundingClientRect().width ?? 0;
                return {
                    inner,
                    result: widthOf(".otf-result"),
                    covers: widthOf(".otf-covers"),
                    scroll: document.documentElement.scrollWidth,
                    view: document.documentElement.clientWidth,
                };
            });
            check(
                measured.inner > 0 &&
                    measured.result >= measured.inner - 2 &&
                    measured.covers >= measured.inner - 2 &&
                    measured.scroll <= measured.view,
                `at ${width} px the results card (${Math.round(measured.result)}) and the cards section (${Math.round(measured.covers)}) are as wide as the content (${Math.round(measured.inner)}), and the page does not scroll sideways (${measured.scroll} in ${measured.view})`,
            );
            await wide.close();
        }
        const phone3 = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        phone3.setDefaultTimeout(WAIT);
        run = await open({ signedIn: false, google: true, signup: "full" }, phone3);
        await run.page
            .getByText(/Full for new people\. Have an account\? Sign in\./)
            .first()
            .waitFor();
        await run.page
            .getByText(/full for new people right now/)
            .first()
            .waitFor();
        check(true, "full: both lines beside the buttons say it is full for new people");
        await phone3.close();
        const phone4 = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        phone4.setDefaultTimeout(WAIT);
        run = await open({ signedIn: false, google: false }, phone4);
        await run.page.getByLabel("Access key").waitFor();
        check(
            (await run.page.getByRole("link", { name: /Sign in with Google/ }).count()) === 0,
            "a server without Google sign-in shows the key box open and no Google button",
        );
        await phone4.close();

        // Every free page on the front page opens signed out, with no sign-in screen.
        const stranger = await browser.newContext({ viewport: { width: 390, height: 844 } });
        stranger.setDefaultTimeout(WAIT);
        for (const tool of ["host", "draft-order", "team-names", "guillotine", "handcuffs"]) {
            run = await open(invited, stranger, `/${tool}/index.html`);
            await run.page.getByRole("heading", { level: 1 }).first().waitFor();
            await run.page.waitForLoadState("networkidle");
            check(
                (await run.page.getByRole("heading", { name: /Sign in to/ }).count()) === 0,
                `${tool}: opens signed out without the sign-in screen`,
            );
            await run.page.close();
        }
        await stranger.close();

        // A laptop: the sentence, the picture and the sign-in button are all in the window.
        run = await open(invited, laptop);
        await run.page.getByRole("heading", { level: 1 }).waitFor();
        await run.page.waitForFunction(() => document.querySelector(".otf-picture")?.complete);
        check(
            (await within(run.page, run.page.getByText(SENTENCE), 800)) &&
                (await within(
                    run.page,
                    run.page.getByRole("link", { name: /Sign in/ }).first(),
                    800,
                )) &&
                (await within(
                    run.page,
                    run.page.getByRole("img", { name: /The Handcuff panel/ }),
                    800,
                )),
            "on a laptop the sentence, the picture and the sign-in button are visible",
        );
        check(await noSideways(run.page), "the front page fits a laptop");
        check(
            (await run.page.getByText(/needs the Chrome extension on a computer once/).count()) ===
                0,
            "a laptop is not given the phone note",
        );
        await run.page.context().clearCookies();

        // Signed in: exactly the draft page of today, with no front page flash left behind.
        const signedIn = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        signedIn.setDefaultTimeout(WAIT);
        run = await open(
            { signedIn: true, google: true, email: "a@b.test", signup: "open" },
            signedIn,
        );
        await run.page.getByRole("button", { name: "Follow the draft" }).waitFor();
        // The page names nobody when signed in with Google (Account does, #1832).
        await run.page.getByRole("link", { name: "Get ready for a draft" }).waitFor();
        check(
            (await run.page.title()) === "Handcuff" &&
                (await run.page
                    .getByRole("heading", { level: 1, name: /help you win your league/ })
                    .count()) === 0,
            "signed in: the draft page, its own title, and the front page is gone",
        );
        await run.page.reload();
        await run.page.getByRole("button", { name: "Follow the draft" }).waitFor();
        check(
            (await run.page.getByRole("heading", { name: /help you win your league/ }).count()) ===
                0,
            "signed in, the next visit goes straight to the draft page",
        );
        await signedIn.close();

        // A link to a draft: the draft page, not the front page.
        const linked = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        linked.setDefaultTimeout(WAIT);
        run = await open(invited, linked, "/?draft=123456789");
        await run.page.getByRole("heading", { name: "Sign in to follow this draft" }).waitFor();
        check(
            (await run.page.getByRole("heading", { name: /help you win your league/ }).count()) ===
                0 && (await run.page.title()) === "Handcuff",
            "a link to a draft asks a signed-out visitor to sign in (#1382)",
        );
        check(
            run.requests.some((url) => DRAFT_CODE.test(url)),
            "the draft page does load the live-draft code",
        );
        await linked.close();
        await laptop.close();
    } finally {
        await browser.close();
        for (const server of servers) server.close();
    }
}

try {
    await main();
    console.log("front page e2e: all passed");
} finally {
    clearTimeout(watchdog);
}
