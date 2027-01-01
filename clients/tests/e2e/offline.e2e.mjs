/* global fetch */
// No signal (#1190) in a real Chromium with the real service worker: the app opened from
// the home screen keeps two files (and the word "installed"), shows its own screen when the server can't be reached,
// and carries on by itself when it can.
//
//   npm run build:dashboard && node tests/e2e/offline.e2e.mjs [screenshot-dir]
//
// The build is served from 127.0.0.1 under /app/, as the backend serves it. "No signal" is
// that server closing every connection. Every wait has a limit, and the whole run is
// stopped after three minutes.
/* global AbortSignal */
import { mkdirSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const LINK = "#lineup/sleeper/1180208371531350016/some_user";
const PAIRS = 11;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The built files under /app/, and nothing else; `state.mode` cuts it off. */
async function app() {
    const files = await serve(join(root, "dist/dashboard"));
    const state = { mode: "up", held: [] };
    const server = createServer(async (request, response) => {
        if (state.mode === "down") return request.socket.destroy();
        if (state.mode === "silent") return void state.held.push(response); // never answered
        if (state.mode === "deploying") return response.writeHead(503).end("restarting");
        const url = new URL(request.url, "http://x");
        if (!url.pathname.startsWith("/app/")) return response.writeHead(404).end("{}");
        const from = `http://127.0.0.1:${files.address().port}${url.pathname.slice(4)}`;
        const answer = await fetch(from, { signal: AbortSignal.timeout(5000) });
        const type = url.pathname.endsWith(".js")
            ? "text/javascript"
            : (answer.headers.get("content-type") ?? "application/octet-stream");
        response.writeHead(answer.status, { "content-type": type, "cache-control": "no-cache" });
        response.end(Buffer.from(await answer.arrayBuffer()));
    });
    await new Promise((done) => server.listen(0, "127.0.0.1", done));
    const stop = () => {
        for (const each of [server, files]) {
            each.close();
            each.closeAllConnections();
        }
    };
    const drop = () => server.closeAllConnections();
    return { base: `http://127.0.0.1:${server.address().port}/app/`, state, stop, drop };
}

/** A phone; `home`: the app was opened from the home screen. */
async function phone(browser, { home = true, ...over } = {}) {
    const context = await browser.newContext({ ...PHONE, ...over });
    context.setDefaultTimeout(WAIT);
    if (home)
        await context.addInitScript(() => {
            Object.defineProperty(globalThis.navigator, "standalone", { value: true });
        });
    return context;
}

const started = (page) =>
    page.waitForFunction(() => document.querySelector("[data-boot]") === null);
const controlled = (page) =>
    page.waitForFunction(() => globalThis.navigator.serviceWorker.controller !== null);
const saved = (page) =>
    page.evaluate(async () => {
        const all = [];
        for (const name of await globalThis.caches.keys())
            for (const request of await (await globalThis.caches.open(name)).keys())
                all.push(new URL(request.url).pathname);
        return all.sort();
    });

/** A tab on the League page with the processor slowed four times, ready to be timed. */
async function slowTab(context, base, { worker }) {
    const page = await context.newPage();
    await page.goto(`${base}league/`);
    if (worker) await controlled(page);
    const session = await context.newCDPSession(page);
    await session.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    return page;
}

/** Milliseconds from asking for the League page until the app has started. */
async function openingTime(page, base) {
    await page.goto(`${base}league/`);
    await started(page);
    return page.evaluate(() => globalThis.performance.now());
}

const median = (numbers) => [...numbers].sort((a, b) => a - b)[(numbers.length - 1) / 2];

/** What the worker adds to opening the League page. The two are opened turn and turn about
 * and each pair compared: the machine's speed changes while another check runs beside this
 * one, and timing all of one and then all of the other read that as the worker's cost
 * (-220 to +400 ms for the same build). */
async function workerCost(plain, home, base) {
    const costs = [];
    const without = [];
    for (let run = 0; run < PAIRS; run += 1) {
        const times = new Map();
        for (const page of run % 2 ? [plain, home] : [home, plain])
            times.set(page, await openingTime(page, base));
        costs.push(times.get(home) - times.get(plain));
        without.push(times.get(plain));
    }
    return { cost: median(costs), without: median(without) };
}

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch(executablePath ? { executablePath } : {});
const { base, state, stop, drop } = await app();
if (shots) mkdirSync(shots, { recursive: true });
try {
    // A browser tab: no worker comes on its own.
    {
        const context = await phone(browser, { home: false });
        const page = await context.newPage();
        await page.goto(`${base}league/`);
        await started(page);
        await page.waitForTimeout(500);
        check(
            (await page.evaluate(
                async () => (await globalThis.navigator.serviceWorker.getRegistrations()).length,
            )) === 0,
            "a browser tab registers no worker",
        );
        await context.close();
    }

    for (const colorScheme of ["dark", "light"]) {
        const context = await phone(browser, { colorScheme });
        const page = await context.newPage();
        await page.goto(`${base}league/`);
        await controlled(page);
        await page.waitForFunction(async () => (await globalThis.caches.keys()).length === 1);
        await page.reload();
        await started(page);
        check(
            JSON.stringify(await saved(page)) ===
                JSON.stringify(["/app/installed", "/app/offline.html", "/app/offline.js"]),
            `the phone keeps the screen, its script and "installed", nothing else (${await saved(page)})`,
        );

        // No signal, then an alert's link. (From another document: a new #part alone would
        // stay on the open page.)
        await page.goto("about:blank");
        state.mode = "down";
        await page.goto(`${base}league/${LINK}`);
        await page.getByRole("heading", { name: "No signal" }).waitFor();
        check(new URL(page.url()).hash === LINK, "our screen keeps the link's address");
        check(
            await page.evaluate(
                () => document.scrollingElement.scrollWidth <= globalThis.innerWidth,
            ),
            "it fits the screen",
        );
        if (shots) await page.screenshot({ path: join(shots, `no-signal-${colorScheme}.png`) });

        // Back online: it opens by itself, at the link, on the Lineup tab.
        state.mode = "up";
        await context.setOffline(true);
        await context.setOffline(false);
        await page.getByRole("button", { name: "Lineup", pressed: true }).waitFor();
        check(true, "back online, the link opens by itself on the Lineup tab");

        // A deploy (503), then a server that says nothing: each time the screen shows with
        // its script at work, so it opens the page by itself when the signal is back. A new
        // tab each, because the screen reloads by itself at most once in 10 seconds.
        for (const mode of ["deploying", "silent"]) {
            const tab = await context.newPage();
            await tab.goto("about:blank");
            state.mode = mode;
            await tab.goto(`${base}league/`, { timeout: 20_000 });
            await tab.getByRole("heading", { name: "No signal" }).waitFor();
            check(true, `${mode} server: our screen shows`);
            state.mode = "up";
            // The restarted server drops what it never answered: left open, those requests
            // hold every connection the browser allows, and nothing new can be asked.
            drop();
            await context.setOffline(true);
            await context.setOffline(false);
            await started(tab);
            await tab.getByRole("heading", { name: "No signal" }).waitFor({ state: "detached" });
            check(true, `${mode} server: its script ran, and the page comes back by itself`);
            await tab.close();
        }

        // Try again, too.
        state.mode = "deploying";
        await page.goto(`${base}league/`);
        await page.getByRole("heading", { name: "No signal" }).waitFor();
        state.mode = "up";
        await page.getByRole("link", { name: "Try again" }).click();
        await started(page);
        check(true, "Try again opens the page");

        // A deploy that ends while the phone was online all along: no `online` event comes.
        const patient = await context.newPage();
        state.mode = "deploying";
        await patient.goto(`${base}league/`);
        await patient.getByRole("heading", { name: "No signal" }).waitFor();
        state.mode = "up";
        await patient.waitForFunction(() => document.querySelector("[data-retry]") === null, null, {
            timeout: 25_000,
        });
        await started(patient);
        check(true, "after a deploy the page opens by itself, with nothing tapped");
        await context.close();
    }

    {
        const plain = await phone(browser, { home: false, serviceWorkers: "block" });
        const context = await phone(browser);
        const { cost, without } = await workerCost(
            await slowTab(plain, base, { worker: false }),
            await slowTab(context, base, { worker: true }),
            base,
        );
        await plain.close();
        await context.close();
        // The aim is 50 ms; a shared CI machine is noisy, so only a clear loss fails. On a
        // loaded one the whole opening takes four times as long (1,205 ms against 330) and
        // the noise grows with it, so there the limit is a quarter of the opening.
        check(
            cost <= Math.max(200, without / 4),
            `the worker adds ${Math.round(cost)} ms to opening League (${Math.round(without)} ms without it)`,
        );
    }
    console.log("e2e: offline ok");
} finally {
    await browser.close();
    stop();
    clearTimeout(watchdog);
}
