// A development build of the extension reloads itself after a rebuild, in a real
// Chromium (see src/extension/dev-reload.ts):
//
//   npm run build:extension && node tests/e2e/dev-reload.e2e.mjs
//
// It loads a copy of dist/extension, "rebuilds" the copy (a new id in dev-build.txt
// and a marked background.js), and checks that the worker holds off while a draft
// page is open and loads the new build once the page is gone. The profile has
// developer mode on, as a browser that loaded the extension unpacked has: without
// it, Chromium disables a reloaded unpacked extension. Nothing reaches the internet,
// every wait has a limit, and the whole run is stopped after a minute and a half.
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";
import { agreeFirst } from "./agreed.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const WAIT = 15_000;
const ALARM = "ontheclock-dev-reload";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

async function main() {
    const work = mkdtempSync(join(tmpdir(), "ontheclock-reload-"));
    const extension = join(work, "extension");
    cpSync(join(root, "dist/extension"), extension, { recursive: true });
    const builtAs = readFileSync(join(extension, "dev-build.txt"), "utf8").trim();
    const manifest = JSON.parse(readFileSync(join(extension, "manifest.json"), "utf8"));
    check(
        builtAs.length > 0 &&
            manifest.permissions.includes("alarms") &&
            manifest.permissions.includes("tabs"),
        "the folder holds a development build",
    );

    const profile = join(work, "profile");
    mkdirSync(join(profile, "Default"), { recursive: true });
    writeFileSync(
        join(profile, "Default", "Preferences"),
        JSON.stringify({ extensions: { ui: { developer_mode: true } } }),
    );
    const executablePath = process.env.OTC_CHROMIUM;
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(executablePath ? { executablePath } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
    });
    context.setDefaultTimeout(WAIT);
    try {
        const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        await agreeFirst(worker);
        check(
            (await worker.evaluate(() => globalThis.__otcRebuilt)) === undefined,
            "the first build is running",
        );

        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in draft page</h1></body></html>",
            }),
        );
        const page = await context.newPage();
        await page.goto("https://sleeper.com/draft/nfl/123");
        await page.locator("#ontheclock-overlay").waitFor({ state: "attached" });
        check(true, "a draft page is open, with the panel");
        // A worker that has just restarted has no links yet; it sees the tab instead.
        const tabs = await worker.evaluate(
            // eslint-disable-next-line no-undef -- runs in the worker, where chrome is defined
            async () => (await chrome.tabs.query({ url: ["https://sleeper.com/draft/*"] })).length,
        );
        check(tabs === 1, "the worker can see the open draft tab");

        // The rebuild: the new files, then (last, as the build does) the new id.
        const background = join(extension, "background.js");
        const code = readFileSync(background, "utf8");
        check(code.includes(builtAs), "the worker has its build id baked in");
        writeFileSync(
            background,
            `globalThis.__otcRebuilt = true;\n${code.replaceAll(builtAs, "rebuilt-0001")}`,
        );
        writeFileSync(join(extension, "dev-build.txt"), "rebuilt-0001\n");

        // Ring the worker's alarm now rather than in half a minute.
        // eslint-disable-next-line no-undef -- runs in the worker, where chrome is defined
        await worker.evaluate((name) => chrome.alarms.create(name, { when: Date.now() }), ALARM);
        await page.waitForTimeout(2500);
        check(
            context.serviceWorkers().includes(worker) &&
                (await worker.evaluate(() => globalThis.__otcRebuilt)) === undefined,
            "with a draft page open, it does not reload",
        );

        const reloaded = context.waitForEvent("serviceworker", { timeout: WAIT });
        await page.close();
        await reloaded;
        // The reload can restart the worker more than once: ask whichever runs now.
        const end = Date.now() + WAIT;
        let rebuilt;
        while (Date.now() < end) {
            for (const running of context.serviceWorkers()) {
                if (running === worker) continue;
                rebuilt ??= await running
                    .evaluate(() => globalThis.__otcRebuilt)
                    .catch(() => undefined);
            }
            if (rebuilt === true) break;
            await new Promise((resolve) => setTimeout(resolve, 200));
        }
        check(rebuilt === true, "once the draft page is closed, it reloads into the new build");

        // A folder out of step with its worker (an id with no new code to go with it)
        // gets one reload, not a reload loop.
        writeFileSync(join(extension, "dev-build.txt"), "rebuilt-0002\n");
        let starts = 0;
        context.on("serviceworker", () => (starts += 1));
        const current = context.serviceWorkers().find((running) => running !== worker);
        // eslint-disable-next-line no-undef -- runs in the worker, where chrome is defined
        await current.evaluate((name) => chrome.alarms.create(name, { when: Date.now() }), ALARM);
        await new Promise((resolve) => setTimeout(resolve, 6000));
        check(
            starts <= 2,
            `an out-of-step folder does not reload over and over (${starts} starts)`,
        );
    } finally {
        await context.close();
        rmSync(work, { recursive: true, force: true });
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
