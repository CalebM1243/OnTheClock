// An old copy of the extension says so, in a real Chromium (src/extension/freshness.ts):
//
//   npm run build:extension && node tests/e2e/freshness.e2e.mjs
//
// A stand-in server publishes a different source fingerprint than the one built into the
// extension. Once the difference is more than a day old, the settings page shows the line
// and the toolbar button the "!". After a "rebuild" (the copy gets the server's fingerprint
// and a new build id) and the extension's self-reload, both are gone. Nothing reaches the
// internet; every wait has a limit and the run is cut off after two minutes.
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { sourceFingerprint } from "../../scripts/source-fingerprint.mjs";
import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 20_000;
const SERVER_SOURCE = "d".repeat(64);
const RELOAD_ALARM = "ontheclock-dev-reload";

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
        const found = await test().catch(() => false);
        if (found) return found;
        await new Promise((resolve) => setTimeout(resolve, 150));
    }
    throw new Error(`e2e: gave up waiting for ${what}`);
}

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-fresh-"));
    const extension = join(work, "extension");
    cpSync(join(root, "dist/extension"), extension, { recursive: true });
    const built = sourceFingerprint(root);
    const background = join(extension, "background.js");
    const code = readFileSync(background, "utf8");
    check(code.includes(built), "the build has its source fingerprint baked in");

    const requests = [];
    const server = createServer((request, response) => {
        requests.push(request.url);
        if (request.url === "/app/build-id.json") {
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ source: SERVER_SOURCE }));
        } else if (request.url === "/api/v1/access") {
            const refused = request.headers.authorization === "Bearer refused-e2e-token";
            response.writeHead(refused ? 401 : 200, { "content-type": "application/json" });
            response.end("{}");
        } else {
            response.writeHead(404).end();
        }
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
        let worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const extensionId = new URL(worker.url()).host;
        // A first install opens the settings page by itself, in a blank tab if one is up.
        // Late on a busy machine, it took over the tab opened below ("interrupted by
        // another navigation", 12-28): wait for it first, as hand-install.e2e.mjs does.
        const welcome = await until("the first install's settings page", async () =>
            context.pages().find((page) => page.url().endsWith("/options.html")),
        );
        await welcome.waitForLoadState();
        await agreeFirst(worker);
        await worker.evaluate(
            ([url, token, builtAs]) =>
                globalThis.chrome.storage.local.set({
                    serverUrl: url,
                    token,
                    // the first difference was seen 25 hours ago, on this build
                    freshnessDiffSince: { since: Date.now() - 25 * 3_600_000, builtAs },
                }),
            [serverUrl, "fresh-e2e-token-0123456789", built],
        );

        // 1. The settings page opens: a look at the server, then the line and the mark.
        const options = await context.newPage();
        await options.goto(`chrome-extension://${extensionId}/options.html`);
        await options.locator("#attention").waitFor({ state: "visible" });
        const line = await options.locator("#attention-lines").innerText();
        check(
            /older than the newest one \(since \w{3}\)/.test(line) &&
                line.includes("chrome://extensions"),
            "an old copy shows the line on the settings page",
        );
        const badge = () => worker.evaluate(() => globalThis.chrome.action.getBadgeText({}));
        check((await badge()) === "!", "and the mark on the toolbar button");
        check(
            requests.includes("/app/build-id.json"),
            "it read the server's published fingerprint",
        );

        // 2. The rebuild: the server's fingerprint and a new id (last), then the self-reload.
        writeFileSync(
            background,
            `globalThis.__otcRebuilt = true;\n${code
                .replaceAll(built, SERVER_SOURCE)
                .replaceAll(
                    readFileSync(join(extension, "dev-build.txt"), "utf8").trim(),
                    "rebuilt-0001",
                )}`,
        );
        writeFileSync(join(extension, "dev-build.txt"), "rebuilt-0001\n");
        const reloaded = context.waitForEvent("serviceworker", { timeout: WAIT });
        await worker.evaluate(
            (name) => globalThis.chrome.alarms.create(name, { when: Date.now() }),
            RELOAD_ALARM,
        );
        await reloaded;
        let fresh;
        await until("the reloaded worker", async () => {
            for (const running of context.serviceWorkers()) {
                if (running === worker) continue;
                if ((await running.evaluate(() => globalThis.__otcRebuilt)) === true) {
                    fresh = running;
                    return true;
                }
            }
            return false;
        });
        worker = fresh;
        check(true, "the extension reloaded itself into the rebuilt copy");

        // 3. The settings page opens again: nothing to say, no mark.
        const again = await context.newPage();
        await again.goto(`chrome-extension://${extensionId}/options.html`);
        await until("the look to finish", async () => {
            const stored = await worker.evaluate(() =>
                globalThis.chrome.storage.local.get("freshnessAttention"),
            );
            return Array.isArray(stored.freshnessAttention);
        });
        check(await again.locator("#attention").isHidden(), "the line is gone");
        check(
            (await worker.evaluate(() => globalThis.chrome.action.getBadgeText({}))) === "",
            "and so is the mark",
        );

        // 4. A refused key shows "Sign in again." and a good one, saved with the settings
        //    page open, takes the line and the mark away without waiting for the next look.
        const sign = (token) =>
            worker.evaluate((t) => globalThis.chrome.storage.local.set({ token: t }), token);
        const shown = async (wanted) =>
            until(
                `the line to ${wanted ? "appear" : "go"}`,
                async () => {
                    const stored = await worker.evaluate(() =>
                        globalThis.chrome.storage.local.get("freshnessAttention"),
                    );
                    const names = (stored.freshnessAttention ?? []).map((l) => l.kind);
                    const mark = await worker.evaluate(() =>
                        globalThis.chrome.action.getBadgeText({}),
                    );
                    return names.includes("sign-in") === wanted && (mark === "!") === wanted;
                },
                8_000,
            );
        await sign("refused-e2e-token");
        await shown(true);
        check(true, "a refused key shows the line and the mark");
        await sign("fresh-e2e-token-0123456789");
        await shown(false);
        check(true, "saving a good key takes both away within seconds");

        // 5. The "keep reading when Chrome is closed" switch: hidden until a league is kept
        //    up to date; ticking it asks for Chrome's `background` permission (optional,
        //    never at install), unticking gives it back.
        const hasBackground = () =>
            worker.evaluate(() =>
                globalThis.chrome.permissions.contains({ permissions: ["background"] }),
            );
        const switchPage = await context.newPage();
        await switchPage.goto(`chrome-extension://${extensionId}/options.html`);
        await until("the page to be ready", () => switchPage.locator("#espn-empty").isVisible());
        check(await switchPage.locator("#espn-closed-box").isHidden(), "no league: no switch");
        check(!(await hasBackground()), "the permission is not granted at install");
        const year = new Date().getFullYear();
        await worker.evaluate(
            (season) =>
                globalThis.chrome.storage.local.set({
                    espnBackgroundLeagues: [
                        {
                            leagueId: "4242",
                            season,
                            teamId: 3,
                            lastSentAt: Date.now(),
                            lastHistoryAt: null,
                            problem: null,
                        },
                    ],
                }),
            new Date().getMonth() < 2 ? year - 1 : year,
        );
        await switchPage.locator("#espn-closed-box").waitFor({ state: "visible" });
        const box = switchPage.locator("#espn-closed");
        check(!(await box.isChecked()), "a league is kept: the switch shows, off at first");
        await box.click();
        await until("the permission", hasBackground);
        check(await box.isChecked(), "ticking it asks for the permission and gets it");
        await box.click();
        await until("the permission to go", async () => !(await hasBackground()));
        check(!(await box.isChecked()), "unticking it gives the permission back");
        // Switching the ESPN reading off takes the switch away and gives the permission back.
        await box.click();
        await until("the permission", hasBackground);
        await switchPage.locator("#espn-on").uncheck();
        await switchPage.locator("#espn-closed-box").waitFor({ state: "hidden" });
        await until("the permission to go", async () => !(await hasBackground()));
        check(true, "switching the ESPN reading off removes the switch and the permission");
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
