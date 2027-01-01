// A page whose script is lost on a weak signal must not stay blank (public/boot-guard.js):
// the League page in a real Chromium with its main script refused once, refused for good,
// and a shared script cut off halfway, and the first screen on a good connection.
//
//   npm run build:dashboard && node tests/e2e/boot-guard.e2e.mjs
//
// Nothing reaches the internet: the build is served from 127.0.0.1. Every wait has a limit,
// and the whole run is stopped after three minutes.
/* global fetch, AbortSignal */
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { launchBrowser } from "./browser.mjs";

import { PHONE, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dist = join(root, "dist/dashboard");
const LINK = "#lineup/sleeper/1180208371531350016/some_user";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The League page's main script, and the first shared script preloaded after it. By place,
 * not by name: which files are joined, and so their names, changes with the pages' code
 * (scripts/join-files-plugin.mjs). */
function scripts() {
    const html = readFileSync(join(dist, "league/index.html"), "utf8");
    const found =
        /<script type="module"[^>]*src="\.\.\/assets\/(league-[^"]+\.js)"[\s\S]*?rel="modulepreload"[^>]*href="\.\.\/assets\/([^"]+\.js)"/.exec(
            html,
        );
    const [, main, shared] = found ?? [];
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
    page.waitForFunction(() => document.querySelector("#app > :not([data-boot])") !== null, null, {
        timeout: 20_000,
    });

/** A real server for the built files that closes the socket halfway through one of them,
 * until `heal()`. `asked()`: how often that file was requested. */
async function cutting(dist, name) {
    const files = await serve(dist);
    // The server below asks this one again after quiet waits: a connection closed for being
    // idle just as it is reused fails the ask ("other side closed").
    files.keepAliveTimeout = 120_000;
    let broken = true;
    let asked = 0;
    const server = createServer(async (request, response) => {
        const path = new URL(request.url, "http://x").pathname;
        const from = `http://127.0.0.1:${files.address().port}${path}`;
        const answer = await fetch(from, { signal: AbortSignal.timeout(5000) });
        const body = Buffer.from(await answer.arrayBuffer());
        const headers = {
            "content-type": answer.headers.get("content-type") ?? "application/octet-stream",
            "content-length": body.length,
            "cache-control": path.startsWith("/assets/")
                ? "public, max-age=31536000, immutable"
                : "no-cache",
        };
        if (path.endsWith(name)) asked += 1;
        response.writeHead(answer.status, headers);
        if (path.endsWith(name) && broken) {
            response.write(body.subarray(0, Math.floor(body.length / 2)));
            setTimeout(() => response.destroy(), 100);
        } else response.end(body);
    });
    server.on("close", () => files.close());
    await new Promise((done) => server.listen(0, "127.0.0.1", done));
    return { server, asked: () => asked, heal: () => (broken = false) };
}

/** The color of a one-pixel screenshot, read back by the browser itself. */
async function pixel(context, png) {
    const reader = await context.newPage();
    const color = await reader.evaluate(async (data) => {
        const picture = new globalThis.Image();
        picture.src = `data:image/png;base64,${data}`;
        await picture.decode();
        const canvas = globalThis.document.createElement("canvas");
        const pen = canvas.getContext("2d");
        pen.drawImage(picture, 0, 0);
        const [r, g, b] = pen.getImageData(0, 0, 1, 1).data;
        return `rgb(${r}, ${g}, ${b})`;
    }, png.toString("base64"));
    await reader.close();
    return color;
}

try {
    check(existsSync(join(dist, "league/index.html")), "the dashboard has been built");
    check(readdirSync(dist).includes("boot-guard.js"), "the guard script is in the build");
    const { main, shared } = scripts();
    const server = await serve(dist);
    const base = `http://127.0.0.1:${server.address().port}/league/`;
    const browser = await launchBrowser();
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
            await page.clock.install();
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
            // Every timer due in those 4 seconds runs; the wait after it lets a load be seen.
            await page.clock.runFor(4000);
            await page.waitForTimeout(250);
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

        // 3b. The connection really closes halfway (not just a short answer), then heals: Reload
        //     asks the server for that script again (Safari's engine would reuse the broken one).
        {
            const real = await cutting(dist, shared);
            const context = await browser.newContext(PHONE);
            const page = await context.newPage();
            await page.goto(`http://127.0.0.1:${real.server.address().port}/league/${LINK}`);
            await page
                .getByText("This is taking long. Your signal may be weak.")
                .waitFor({ state: "visible", timeout: 20_000 });
            const before = real.asked();
            real.heal();
            await page.getByRole("link", { name: "Reload" }).click();
            await started(page);
            check(real.asked() > before, "Reload asked the server for the cut-off script again");
            await context.close();
            real.server.closeAllConnections();
            real.server.close();
        }

        // 3c. Before the scripts arrive, the whole screen has the page's color, in both modes.
        for (const [scheme, want] of [
            ["dark", "rgb(26, 18, 16)"],
            ["light", "rgb(245, 239, 227)"],
        ]) {
            const context = await browser.newContext({ ...PHONE, colorScheme: scheme });
            const page = await context.newPage();
            await page.route("**/*.js", () => undefined); // no script ever arrives
            await page.goto(base, { waitUntil: "commit" });
            await page.waitForSelector("[data-boot]", { state: "attached" });
            const shot = await page.screenshot({
                clip: { x: 0, y: 0, width: 1, height: 1 },
                timeout: 10_000,
            });
            const corner = await pixel(context, shot);
            check(corner === want, `${scheme}: the corner of the screen is ${corner}, not white`);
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
