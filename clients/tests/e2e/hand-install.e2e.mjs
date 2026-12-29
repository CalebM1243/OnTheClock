// A copy installed by hand (the zip from /app/extension/) tells its owner when it is out of
// date, in a real Chromium (src/extension/freshness.ts, "hand" kind):
//
//   node tests/e2e/hand-install.e2e.mjs
//
// It builds the hand-install build (the one `npm run package:extension` zips), and a
// stand-in server publishes a different fingerprint for the extension's own code. Once the
// difference is a day old the settings page says to download the new zip, with a link to
// /app/extension/, and the toolbar button shows "!". When the server publishes the same
// extension fingerprint but a different whole-source one (a change only to dashboard pages),
// there is nothing to say. Nothing reaches the internet; the run is cut off after two minutes.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { extensionFingerprint } from "../../scripts/extension-fingerprint.mjs";
import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 20_000;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 120 seconds, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

async function until(what, test, ms = WAIT) {
    const end = Date.now() + ms;
    while (Date.now() < end) {
        if (await test().catch(() => false)) return;
        await new Promise((resolve) => setTimeout(resolve, 150));
    }
    throw new Error(`e2e: gave up waiting for ${what}`);
}

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-hand-"));
    const built = join(root, "dist", "hand-e2e");
    execFileSync(
        process.execPath,
        [join(root, "scripts", "build-extension.mjs"), "--hand", "--out", built],
        { stdio: "ignore", timeout: 120_000 },
    );
    const extension = join(work, "extension");
    cpSync(built, extension, { recursive: true });
    rmSync(built, { recursive: true, force: true });
    const mine = extensionFingerprint(root);
    check(
        readFileSync(join(extension, "background.js"), "utf8").includes(mine),
        "the hand-install build has the extension's fingerprint baked in",
    );

    const published = { source: "e".repeat(64), extension: "d".repeat(64) };
    const server = createServer((request, response) => {
        if (request.url === "/app/build-id.json") {
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify(published));
        } else if (request.url === "/api/v1/access") {
            response.writeHead(200, { "content-type": "application/json" }).end("{}");
        } else response.writeHead(404).end();
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;

    const profile = join(work, "profile");
    mkdirSync(join(profile, "Default"), { recursive: true });
    writeFileSync(
        join(profile, "Default", "Preferences"),
        JSON.stringify({ extensions: { ui: { developer_mode: true } } }),
    );
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
    });
    context.setDefaultTimeout(WAIT);
    try {
        const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const extensionId = new URL(worker.url()).host;
        await agreeFirst(worker);
        await worker.evaluate(
            ([url, token, builtAs]) =>
                globalThis.chrome.storage.local.set({
                    serverUrl: url,
                    token,
                    freshnessDiffSince: { since: Date.now() - 25 * 3_600_000, builtAs },
                }),
            [serverUrl, "hand-e2e-token-0123456789", mine],
        );
        // A first install opens the settings page by itself, in whatever empty tab there is:
        // let that finish, or it can take the tab opened next.
        const welcome = () => context.pages().find((page) => page.url().endsWith("/options.html"));
        for (let i = 0; welcome() === undefined && i < 400; i += 1)
            await new Promise((resolve) => setTimeout(resolve, 50));
        await welcome()?.waitForLoadState();
        const options = await context.newPage();
        await options.goto(`chrome-extension://${extensionId}/options.html`);
        await options.locator("#attention").waitFor({ state: "visible" });
        const line = await options.locator("#attention-lines").innerText();
        check(
            line.startsWith(
                "A newer Handcuff is ready. Download it, replace the folder's contents, then press the round arrow on chrome://extensions.",
            ),
            "a day after the server has newer extension code, the settings page says to download it",
        );
        const link = options.locator("#attention-lines a");
        await link.waitFor({ state: "visible" });
        check(
            (await link.getAttribute("href")) === `${serverUrl}/app/extension/`,
            "with a link to the server's extension page",
        );
        const badge = () => worker.evaluate(() => globalThis.chrome.action.getBadgeText({}));
        check((await badge()) === "!", "and the mark on the toolbar button");

        // A change only to dashboard pages: the extension's fingerprint is the same.
        published.extension = mine;
        // The 25-hour-old difference stays: the line goes only if the extension's own
        // fingerprint is what is compared.
        const again = await context.newPage();
        await again.goto(`chrome-extension://${extensionId}/options.html`);
        await until("the look to clear the line", async () => {
            const stored = await worker.evaluate(() =>
                globalThis.chrome.storage.local.get("freshnessAttention"),
            );
            return (
                Array.isArray(stored.freshnessAttention) && stored.freshnessAttention.length === 0
            );
        });
        check(
            (await badge()) === "",
            "a dashboard-only change (same extension fingerprint) asks for nothing",
        );
    } finally {
        await context.close();
        server.close();
        rmSync(work, { recursive: true, force: true });
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
        process.exit(0);
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
