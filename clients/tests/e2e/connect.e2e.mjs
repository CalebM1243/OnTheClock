// Does the panel connect? The built extension in a real Chromium, with the extension's
// worker feeding Sleeper's picks to a stand-in server and the panel following the draft
// over a websocket to it. Fails if the panel never connects. With OTC_E2E_BREAK=1 the
// stand-in server drops every websocket, so this script must fail: the CI job runs it
// that way too and requires the failure (the proof that the check can fail).
//
//   npm run build:extension && node tests/e2e/connect.e2e.mjs
//
// Nothing reaches the internet; every wait has a limit and the run is cut off after
// 90 seconds whatever happens.
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { agreeFirst } from "./agreed.mjs";

// Lets `context.route` see the extension worker's own requests (Sleeper's API).
process.env.PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS = "1";
const { chromium } = await import("playwright-core");
const { panelOf } = await import("./panel.mjs");
const { standInServer } = await import("./server.mjs");

const root = fileURLToPath(new URL("../..", import.meta.url));
const extension = join(root, "dist/extension");
const BROKEN = process.env.OTC_E2E_BREAK === "1";
const TOKEN = "connect-e2e-token-0123456789";
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");

const watchdog = setTimeout(() => {
    console.error("connect e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000);

function check(ok, what) {
    if (!ok) throw new Error(`connect e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const { server, hellos, feeds } = standInServer(recorded, { refuseChannel: BROKEN });

async function main() {
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const profile = mkdtempSync(join(tmpdir(), "ontheclock-connect-"));
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 1440, height: 900 },
    });
    try {
        const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
        await agreeFirst(worker);
        // The settings a person saves on the options page.
        await worker.evaluate(
            ([serverUrl, token]) => globalThis.chrome.storage.local.set({ serverUrl, token }),
            [serverUrl, TOKEN],
        );
        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in draft page</h1></body></html>",
            }),
        );
        const sleeperReads = [];
        await context.route("https://api.sleeper.app/**", (route) => {
            const url = new URL(route.request().url());
            sleeperReads.push(url.pathname);
            const picks = url.pathname.endsWith("/picks");
            return route.fulfill({
                contentType: "application/json",
                headers: { "access-control-allow-origin": "*" },
                body: JSON.stringify(
                    picks ? [] : { draft_id: "123", type: "snake", status: "drafting" },
                ),
            });
        });
        const page = await context.newPage();
        const cdp = await context.newCDPSession(page);
        await cdp.send("Runtime.enable");
        const panel = panelOf(page, cdp);
        await page.goto("https://sleeper.com/draft/nfl/123");

        await panel.see("Which team is yours?");
        check(hellos.length === 1, "the panel opened the draft's channel on the server");
        check(
            feeds.length >= 1 && feeds[0].authorization === `Bearer ${TOKEN}`,
            "the extension fed Sleeper's picks to the server, with the key",
        );
        check(
            sleeperReads.some((p) => p.endsWith("/draft/123/picks")),
            "the worker read the picks from Sleeper's API",
        );
        await panel.click(".otc-picker button", { index: 1 });
        await panel.see("Best pick now");
        check(true, "the panel connects and shows advice");
    } finally {
        await context.close().catch(() => undefined);
        rmSync(profile, { recursive: true, force: true });
        server.close();
        clearTimeout(watchdog);
    }
}

main().then(
    () => process.exit(process.exitCode ?? 0),
    (error) => {
        console.error(error);
        process.exit(1);
    },
);
