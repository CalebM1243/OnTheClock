// Sign in with Google on every page that asks for an access key (issue 951), in a real
// Chromium: with Google on, all twelve pages offer the button and it comes back to the
// same page; with it off, they show today's key form and no Google link; a server that
// never answers /auth/me leaves the key form working. A phone (390 px) and the smallest
// phone (360 px) must not scroll sideways.
//
//   npm run build:dashboard && node tests/e2e/google-signin.e2e.mjs
//
// Nothing here reaches the internet: the built site is served from 127.0.0.1 under /app/
// (as the backend does) and every request the pages make is answered here.
import { existsSync, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, posix } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, SMALL_PHONE, WAIT, check } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const folder = join(root, "dist/dashboard");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" };
const PAGES = [
    "/app/",
    "/app/league/",
    "/app/board/",
    "/app/practice/",
    "/app/keepers/",
    "/app/scouting/",
    "/app/cheatsheet/",
    "/app/stats/",
    "/app/strategies/",
    "/app/rewind/",
    "/app/dynasty/",
    "/app/account/",
];
const GOOGLE = { name: "Sign in with Google" };
/** Pages that are nothing without an account: their title and the sign-in screen (#1304). */
const GATED = ["league", "board", "scouting", "rewind", "dynasty", "account"].map(
    (page) => `/app/${page}/`,
);

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The built site under /app/, the way the backend serves it. */
function serveApp() {
    const server = createServer((request, response) => {
        const url = new URL(request.url, "http://x");
        const path = posix.normalize(decodeURIComponent(url.pathname)).replace(/^\/app/, "");
        let file = join(folder, path);
        if (!file.startsWith(folder) || !existsSync(file) || !statSync(file).isFile())
            file = join(folder, path.endsWith("/") ? path : "", "index.html");
        if (!existsSync(file)) file = join(folder, "index.html");
        response.setHeader("content-type", TYPES[extname(file)] ?? "application/octet-stream");
        // With the stats closed, as here, the server takes a drawn page's drawing out.
        const body = readFileSync(file);
        response.end(
            extname(file) === ".html"
                ? body
                      .toString("utf8")
                      .replace(/<!--drawn-->.*?<!--\/drawn-->/gs, (part) =>
                          part.includes("<main") ? '<main id="app"></main>' : "",
                      )
                : body,
        );
    });
    return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** A signed-out visitor: every API read is turned away (401), `/auth/me` as `me` says. */
async function visitor(browser, settings, me) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT);
    page.errors = [];
    page.on("pageerror", (error) => {
        // Our page fades out and "Google" doesn't take part (#1503): the browser says so, and
        // core/reports.ts leaves it out too.
        if (!error.message.startsWith("Transition was")) page.errors.push(error.message);
    });
    await page.route("**/auth/me", me);
    await page.route("**/api/**", (route) => json(route, { detail: "no" }, 401));
    return page;
}

/** What a page needs done before it asks for a sign-in: nothing, or one first step. */
const FIRST_STEP = {
    "/app/practice/": async (page) =>
        // Signed out with Google on, the button says so (issue #1130).
        page
            .getByRole("button", { name: /^(Start the practice draft|Sign in and start)$/ })
            .click(),
    "/app/keepers/": async (page) => {
        await page.getByText("Read my keepers from Sleeper").click();
        await page.getByLabel("League link or id").fill("1180208371531350016");
        await page.getByLabel("Your Sleeper username").fill("me_1");
        await page.getByRole("button", { name: "Read my league" }).click();
    },
    "/app/cheatsheet/": async (page) => {
        await page.getByRole("button", { name: "A Sleeper draft" }).click();
        await page.getByLabel("Sleeper draft link or ID").fill("1180208371531350016");
        await page.getByRole("button", { name: "Find the teams" }).click();
    },
};

/** Open the page and get to where it asks for a sign-in. */
async function reachSignIn(page, base, path) {
    await page.goto(`${base}${path}`);
    await FIRST_STEP[path]?.(page);
}

/** Practice's own button signs in (it keeps the form's choices first): one press goes to
 * Google and back to the page. */
async function practiceSignsIn(page, base, path, device) {
    try {
        await page.route("**/auth/google/start**", (route) =>
            route.fulfill({ status: 200, contentType: "text/html", body: "Google" }),
        );
        await page.goto(`${base}${path}`);
        await page.getByRole("button", { name: /^Sign in( and start)?$/ }).click();
        await page.waitForURL("**/auth/google/start**");
        const url = new URL(page.url());
        const went = url.pathname + url.search;
        const want = `/auth/google/start?next=${encodeURIComponent(path)}`;
        if (went !== want) return [`${path} ${device}: the button goes to ${went}`];
    } catch (error) {
        return [`${path} ${device}: the button doesn't sign in (${error.message})`];
    }
    return page.errors.map((e) => `${path} ${device}: page error ${e}`);
}

/** A signed-out visitor never sees the page before the sign-in screen (#1304): with the
 * sign-in answer a second late, nothing of the page may be drawn at any moment. */
async function flashes(browser, base, path) {
    const page = await visitor(browser, PHONE, async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        await json(route, { google: true, signedIn: false, email: null });
    });
    await page.addInitScript(() => {
        const inside =
            ".ots-frame > :not(header, footer) :is(input, select, button), .ots-frame .ots-card";
        new globalThis.MutationObserver(() => {
            for (const found of document.querySelectorAll(inside))
                if (found.closest(".ots-gate") === null && found.getClientRects().length > 0)
                    globalThis.sawPage ??= `${found.tagName} ${found.className}`;
        }).observe(document, { childList: true, subtree: true });
    });
    let seen;
    try {
        await page.goto(`${base}${path}`);
        await page.getByRole("link", GOOGLE).waitFor();
        seen = await page.evaluate(() => globalThis.sawPage);
    } catch (error) {
        seen = error.message;
    }
    await page.close();
    return seen === undefined ? [] : [`${path}: the page flashed before sign-in: ${seen}`];
}

async function main() {
    const server = await serveApp();
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const problems = [];
        for (const [device, settings] of [
            ["phone", PHONE],
            ["360px", SMALL_PHONE],
        ]) {
            for (const path of PAGES) {
                // Google on: the button, coming back here, and no sideways scroll.
                const on = await visitor(browser, settings, (route) =>
                    json(route, { google: true, signedIn: false, email: null }),
                );
                if (path === "/app/practice/") {
                    problems.push(...(await practiceSignsIn(on, base, path, device)));
                    await on.close();
                } else {
                    try {
                        await reachSignIn(on, base, path);
                        const link = on.getByRole("link", GOOGLE).first();
                        await link.waitFor();
                        // The front page comes back to League (the lineup, or the draft before one).
                        const back = path === "/app/" ? "/app/league/" : path;
                        const want = `/auth/google/start?next=${encodeURIComponent(back)}`;
                        const href = await link.getAttribute("href");
                        if (href !== want) problems.push(`${path} ${device}: link goes to ${href}`);
                        if (GATED.includes(path)) {
                            // League's own box, "See your own league first" (#3217), comes late.
                            const box = path === "/app/league/" ? 1 : 0;
                            if (box === 1)
                                await on.getByLabel("See your own league first").waitFor();
                            const shown = await on.evaluate(() => ({
                                gate: document.querySelectorAll(".ots-gate").length,
                                cards: document.querySelectorAll(".ots-frame > section, main")
                                    .length,
                                fields: [
                                    ...document.querySelectorAll(
                                        ".ots-frame > :not(footer) :is(input, select)",
                                    ),
                                ].filter((el) => el.checkVisibility()).length,
                                buttons: document.querySelectorAll(".ots-gate a, .ots-gate button")
                                    .length,
                                tabs: document.querySelectorAll(
                                    '[role="tab"], form:not(.otd-setup)',
                                ).length,
                            }));
                            if (shown.gate !== 1 || shown.fields !== box || shown.tabs !== box)
                                problems.push(`${path} ${device}: ${JSON.stringify(shown)}`);
                        }
                        const wide = await on.evaluate(
                            () => document.documentElement.scrollWidth - globalThis.innerWidth,
                        );
                        if (wide > 1)
                            problems.push(`${path} ${device}: ${wide} px sideways scroll`);
                    } catch (error) {
                        problems.push(`${path} ${device}: no Google button (${error.message})`);
                    }
                    problems.push(...on.errors.map((e) => `${path} ${device}: page error ${e}`));
                    await on.close();
                }

                // Google off: today's key form, no Google link.
                const off = await visitor(browser, settings, (route) =>
                    json(route, { google: false, signedIn: false, email: null }),
                );
                try {
                    await reachSignIn(off, base, path);
                    await off.waitForTimeout(400);
                    if ((await off.getByRole("link", GOOGLE).count()) > 0)
                        problems.push(`${path} ${device}: Google link with Google off`);
                } catch (error) {
                    problems.push(`${path} ${device}: ${error.message}`);
                }
                await off.close();
            }
        }
        for (const path of GATED) problems.push(...(await flashes(browser, base, path)));
        // A server that never answers /auth/me: the key form shows and the page works.
        const slow = await visitor(browser, PHONE, () => new Promise(() => undefined));
        await slow.goto(`${base}/app/board/`);
        await slow.getByLabel("Access key").waitFor();
        await slow.close();
        if (problems.length > 0) {
            for (const line of problems) console.error(line);
            throw new Error(`e2e: ${problems.length} problems with Google sign-in`);
        }
        check(true, `${PAGES.length} pages x 2 phones offer Google, and today's form without it`);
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
