// A page whose script is lost on a weak signal must not stay blank (public/boot-guard.js):
// the League page in a real Chromium with its main script refused once, refused for good,
// and a shared script cut off halfway, and the first screen on a good connection.
//
//   npm run build:dashboard && node tests/e2e/boot-guard.e2e.mjs
//
// Nothing reaches the internet: the build is served from 127.0.0.1. Every wait has a limit,
// and the whole run is stopped after three minutes.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dist = join(root, "dist/dashboard");
const LINK = "#lineup/sleeper/1180208371531350016/some_user";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The League page's main script, and a shared script it preloads. */
function scripts() {
    const html = readFileSync(join(dist, "league/index.html"), "utf8");
    const main = /<script type="module"[^>]*src="\.\.\/assets\/(league-[^"]+\.js)"/.exec(html)?.[1];
    const shared = /rel="modulepreload"[^>]*href="\.\.\/assets\/((?:load|styles)-[^"]+\.js)"/.exec(
        html,
    )?.[1];
    if (main === undefined || shared === undefined) throw new Error("e2e: no scripts found");
    return { main, shared };
}

async function open(browser, server, handle) {
    const context = await browser.newContext(PHONE);
    const page = await context.newPage();
    const pages = [];
    page.on("request", (request) => {
        if (request.url().includes("/league/") && request.resourceType() === "document")
            pages.push(request.url());
    });
    // Our own server answers; anything else (the API) is a plain refusal, as offline would be.
    await page.route("**/*", (route) => {
        const url = route.request().url();
        if (
            url.startsWith(`http://127.0.0.1:${server.address().port}/`) &&
            !url.includes("/api/")
        ) {
            const handled = handle(route, url);
            if (handled !== false) return handled;
            return route.continue();
        }
        return route.fulfill({ status: 503, body: "{}" });
    });
    return { context, page, pages };
}

/** The app has read the league out of the link (it then clears the #part from the bar). */
const opened = (page) =>
    page.evaluate(() =>
        JSON.stringify({ ...globalThis.localStorage }).includes("1180208371531350016"),
    );

const started = (page) =>
    page.waitForFunction(() => document.querySelector("[data-boot]") === null, null, {
        timeout: 20_000,
    });

try {
    check(existsSync(join(dist, "league/index.html")), "the dashboard has been built");
    check(readdirSync(dist).includes("boot-guard.js"), "the guard script is in the build");
    const { main, shared } = scripts();
    const server = await serve(dist);
    const base = `http://127.0.0.1:${server.address().port}/league/`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        // 1. The main script refused once: the page opens by itself, at the league in the link.
        {
            let refused = 0;
            const { context, page, pages } = await open(browser, server, (route, url) => {
                if (url.includes(main) && refused++ === 0) return route.abort("connectionrefused");
                return false;
            });
            await page.goto(base + LINK);
            await started(page);
            check(refused >= 2, "the main script was asked for again after it was refused");
            check(pages.length === 2, `the page reloaded once by itself (${pages.length} loads)`);
            check(await opened(page), "the app opened the league in the link after the reload");
            await context.close();
        }

        // 2. Refused for good: two reloads, then the words and a working Reload link.
        {
            let open_ = false;
            const { context, page, pages } = await open(browser, server, (route, url) => {
                if (url.includes(main) && !open_) return route.abort("connectionrefused");
                return false;
            });
            await page.goto(base + LINK);
            await page
                .getByText("This is taking long. Your signal may be weak.")
                .waitFor({ state: "visible", timeout: 20_000 });
            check(pages.length === 3, `two reloads and no more (${pages.length} loads)`);
            check(
                await page.getByText("Opening Handcuff…").isVisible(),
                "the opening words stay on screen",
            );
            check(new URL(page.url()).hash === LINK, "the address and its #part are untouched");
            await page.waitForTimeout(4000);
            check(pages.length === 3, "no endless loop: still three loads after 4 more seconds");
            open_ = true;
            await page.getByRole("link", { name: "Reload" }).click();
            await started(page);
            check(await opened(page), "Reload kept the address too: the app opened its league");
            await context.close();
        }

        // 3. A shared script cut off halfway behaves the same.
        {
            let cut = true;
            const { context, page, pages } = await open(browser, server, (route, url) => {
                if (url.includes(shared) && cut) {
                    const body = readFileSync(join(dist, "assets", shared), "utf8");
                    return route.fulfill({
                        status: 200,
                        contentType: "text/javascript",
                        body: body.slice(0, Math.floor(body.length / 2)),
                    });
                }
                return false;
            });
            await page.goto(base + LINK);
            await page
                .getByText("This is taking long. Your signal may be weak.")
                .waitFor({ state: "visible", timeout: 20_000 });
            check(
                pages.length === 3,
                `cut off for good: two reloads, then the words (${pages.length})`,
            );
            cut = false;
            await page.getByRole("link", { name: "Reload" }).click();
            await started(page);
            await context.close();
        }

        // 4. A good connection: no words flash, the app replaces them, nothing reloads.
        {
            const { context, page, pages } = await open(browser, server, (route, url) => {
                // A slow script, but not a lost one.
                if (url.includes(main)) return (setTimeout(() => route.continue(), 700), undefined);
                return false;
            });
            await page.goto(base, { waitUntil: "commit" });
            await page.waitForSelector("[data-boot]", { state: "attached" });
            const early = await page.evaluate(() => {
                const words = document.querySelector(".otc-boot-first");
                return words === null ? "gone" : globalThis.getComputedStyle(words).visibility;
            });
            check(
                early === "hidden" || early === "gone",
                `no flash in the first second (${early})`,
            );
            await started(page);
            check(
                (await page.getByText("Opening Handcuff…").count()) === 0,
                "the words are gone once the app has started",
            );
            check(pages.length === 1, "nothing reloaded on a good connection");
            await context.close();
        }

        // 5. The guard script itself never answers: the app starts all the same.
        {
            const { context, page } = await open(browser, server, (route, url) => {
                if (url.includes("boot-guard.js")) return undefined; // left hanging
                return false;
            });
            await page.goto(base + LINK, { waitUntil: "commit" });
            await started(page);
            await context.close();
        }

        // 6. The guard arrives late, after the main script was already refused: still recovers.
        {
            let refused = 0;
            const { context, page, pages } = await open(browser, server, (route, url) => {
                if (url.includes(main) && refused++ === 0) return route.abort("connectionrefused");
                if (url.includes("boot-guard.js")) {
                    setTimeout(() => route.continue(), 1500);
                    return undefined;
                }
                return false;
            });
            await page.goto(base + LINK);
            await started(page);
            check(pages.length === 2, `a late guard still brought the page back (${pages.length})`);
            await context.close();
        }

        // 7. The first page (/app/) fetches the piece it needs after it has loaded. A slow
        // download is waited for, not reloaded (the reload would throw it away), for a visit
        // with a key saved and for a stranger.
        for (const [piece, saved] of [
            [/boot-app-.*\.js/, true],
            [/open-.*\.js/, false],
        ]) {
            const context = await browser.newContext(PHONE);
            if (saved)
                await context.addInitScript(() =>
                    globalThis.localStorage.setItem(
                        "ontheclock.dashboard.v1",
                        JSON.stringify({ token: "otc_x" }),
                    ),
                );
            const page = await context.newPage();
            let loads = 0;
            page.on("load", () => loads++);
            await page.route(piece, async (route) => {
                await new Promise((done) => setTimeout(done, 6000));
                await route.continue().catch(() => {});
            });
            await page.goto(`http://127.0.0.1:${server.address().port}/`);
            await started(page);
            check(loads === 1, `a piece that takes 6 s is waited for, no reload (${loads} loads)`);
            await context.close();
        }

        // 8. The piece is refused: the guard is told at once and reloads, as for a lost script.
        {
            const context = await browser.newContext(PHONE);
            await context.addInitScript(() =>
                globalThis.localStorage.setItem(
                    "ontheclock.dashboard.v1",
                    JSON.stringify({ token: "otc_x" }),
                ),
            );
            const page = await context.newPage();
            let asked = 0;
            await page.route(/boot-app-.*\.js/, (route) =>
                ++asked <= 1 ? route.abort("connectionrefused") : route.continue(),
            );
            await page.goto(`http://127.0.0.1:${server.address().port}/`);
            await started(page);
            check(asked >= 2, `a refused piece is fetched again by a reload (${asked} asks)`);
            await context.close();
        }
    } finally {
        await browser.close();
        server.close();
    }
    console.log("e2e: boot guard ok");
} finally {
    clearTimeout(watchdog);
}
