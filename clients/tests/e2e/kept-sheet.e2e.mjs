/* global fetch, AbortSignal */
// The cheat sheet kept on the phone (#1985), with the real service worker: made, kept, then
// with no signal the app shows its screen, one tap opens the sheet and a player is read.
//
//   npm run build:dashboard && node tests/e2e/kept-sheet.e2e.mjs [screenshot-dir]
//
// The build and a made-up sheet are served from 127.0.0.1 under /app/; "no signal" is that
// server closing every connection. It runs in Chromium and, with OTC_ENGINE=webkit, WebKit.
import { mkdirSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { contextWithStore, launchBrowser } from "./browser.mjs";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const made = JSON.parse(readFileSync(join(root, "tests/fixtures/sheet-12x16.json"), "utf8"));
/** The server's answer for a sheet, around the made-up board and odds. */
const SHEET = JSON.stringify({
    snapshot: {
        version: 1,
        picksMade: 0,
        context: {
            season: "2027",
            settings: { teams: made.teams, rounds: 16, draftType: "snake", reversalRound: 0 },
            slotToManagerId: Object.fromEntries(
                Array.from({ length: made.teams }, (_, i) => [i + 1, `m${i + 1}`]),
            ),
            tradedPicks: [],
            managers: [],
            roster: {
                slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1 },
                positionLimits: {},
            },
        },
    },
    advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
    availability: made.availability,
    noOddsBecause: null,
    board: made.board,
});

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

async function app() {
    const files = await serve(join(root, "dist/dashboard"));
    const state = { down: false };
    const server = createServer(async (request, response) => {
        if (state.down) return request.socket.destroy();
        const url = new URL(request.url, "http://x");
        const json = { "content-type": "application/json" };
        if (url.pathname === "/api/v1/sheet") return response.writeHead(200, json).end(SHEET);
        if (!url.pathname.startsWith("/app/")) return response.writeHead(404, json).end("{}");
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

const browser = await launchBrowser();
const { base, state, stop, drop } = await app();
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const colorScheme of ["dark", "light"]) {
        state.down = false;
        const context = await contextWithStore(browser, { ...PHONE, colorScheme });
        context.setDefaultTimeout(WAIT);
        await context.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            );
        });
        const page = await context.newPage();
        await page.goto(`${base}cheatsheet/`);
        await page.getByRole("button", { name: "Make my sheet" }).click();
        await page.getByRole("button", { name: "Keep on this phone" }).click();
        await page.getByText("Kept on this phone, made").waitFor();
        const name = await page.locator(".cs-tier .cs-player").first().innerText();
        check(name.trim() !== "", "the sheet on the screen names a player");
        await page.waitForFunction(async () =>
            (await globalThis.caches.keys()).some((n) => n.startsWith("otc-offline-")),
        );
        await page.waitForFunction(() => globalThis.navigator.serviceWorker.controller !== null);
        if (shots) await page.screenshot({ path: join(shots, `kept-${colorScheme}.png`) });

        state.down = true;
        drop();
        await page.goto(`${base}league/`);
        await page.getByRole("heading", { name: "No signal" }).waitFor();
        const open = page.getByRole("link", { name: /Open your cheat sheet/ });
        await open.waitFor();
        if (shots) await page.screenshot({ path: join(shots, `no-signal-${colorScheme}.png`) });
        await open.click();
        await page.getByRole("heading", { name: "Your picks" }).waitFor();
        const read = await page.locator("main li").first().innerText();
        check(read.includes(name.trim().split(" ")[0]), `a player is read with no signal: ${read}`);
        check(
            await page.evaluate(
                () => globalThis.document.scrollingElement.scrollWidth <= globalThis.innerWidth,
            ),
            "it fits the screen",
        );
        if (shots) await page.screenshot({ path: join(shots, `sheet-${colorScheme}.png`) });
        await context.close();
    }
    console.log("e2e: kept sheet ok");
} finally {
    await browser.close();
    stop();
    clearTimeout(watchdog);
}
