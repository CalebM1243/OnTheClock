// The draft grade card in the built extension, on a (stand-in) Sleeper page whose rules
// refuse every picture, font and connection address: the panel opens the card, and Copy
// and Save both hand over a PNG.
//
//   npm run build:extension && node tests/e2e/grade-card.e2e.mjs
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { agreeFirst } from "./agreed.mjs";
import { panelOf } from "./panel.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const extension = join(root, "dist/extension");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
const TOKEN = "e2e-token-0123456789";
const STRICT =
    "default-src 'none'; img-src 'none'; font-src 'none'; connect-src 'none'; style-src 'unsafe-inline'";
const PNG = "137,80,78,71,13,10,26,10";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

// The recorded draft, over: its last board again as complete, then its report.
const live = recorded.findLast((message) => message.type === "live");
const report = recorded.findLast((message) => message.type === "report");
const over = {
    ...live,
    feed: "finished",
    snapshot: { ...live.snapshot, status: "complete", onTheClock: null },
};
const { server } = standInServer(
    [...recorded.filter((message) => message.type !== "report"), over, report],
    { access: { token: TOKEN, account: "tester" } },
);

async function main() {
    check(existsSync(join(extension, "manifest.json")), "the extension has been built");
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const profile = mkdtempSync(join(tmpdir(), "ontheclock-card-"));
    const executablePath = process.env.OTC_CHROMIUM;
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(executablePath ? { executablePath } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 1440, height: 900 },
        acceptDownloads: true,
    });
    context.setDefaultTimeout(20_000);
    try {
        const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
        const extensionId = new URL(worker.url()).host;
        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                headers: { "content-security-policy": STRICT },
                body: "<!doctype html><html><body><h1>A stand-in draft page</h1></body></html>",
            }),
        );
        await context.route("https://api.sleeper.app/**", (route) =>
            route.fulfill({ contentType: "application/json", body: "{}" }),
        );
        await context.grantPermissions(["clipboard-read", "clipboard-write"], {
            origin: "https://sleeper.com",
        });
        // A first install opens the settings page by itself, in whatever empty tab there is:
        // let that finish, or it can interrupt the visit below.
        const welcome = () => context.pages().find((page) => page.url().endsWith("/options.html"));
        for (let i = 0; welcome() === undefined && i < 400; i += 1)
            await new Promise((resolve) => setTimeout(resolve, 50));
        await welcome()?.waitForLoadState();
        await agreeFirst(worker);
        const options = await context.newPage();
        await options.goto(`chrome-extension://${extensionId}/options.html`);
        if (!(await options.locator("#advanced").evaluate((d) => d.open)))
            await options.click("#advanced summary");
        await options.fill("#serverUrl", `${serverUrl}/`);
        await options.fill("#token", TOKEN);
        await options.click("#save");
        await options.locator("#result").getByText("Saved.").waitFor();
        // The team, as the panel remembers it from during the draft.
        await options.evaluate(() => globalThis.chrome.storage.sync.set({ slots: { 123: 2 } }));
        await options.close();

        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(String(error)));
        const cdp = await context.newCDPSession(page);
        const panel = panelOf(page, cdp);
        await page.goto("https://sleeper.com/draft/nfl/123");
        await panel.see("Share my grade");
        await panel.click("button", { text: "Share my grade" });
        await panel.see("Save picture");
        await panel.has(".otc-card-share canvas");
        check(true, "the panel draws the card on a page with strict rules");
        if (process.env.OTC_SHOTS) {
            await page.screenshot({ path: join(process.env.OTC_SHOTS, "panel.png") });
        }

        const [download] = await Promise.all([
            page.waitForEvent("download"),
            panel.click("button", { text: "Save picture" }),
        ]);
        const saved = readFileSync(await download.path());
        check(
            saved.subarray(0, 8).join() === PNG &&
                download.suggestedFilename() === "handcuff-draft.png",
            `Save gives a PNG (${saved.length} bytes)`,
        );
        if (process.env.OTC_SHOTS) await download.saveAs(join(process.env.OTC_SHOTS, "card.png"));

        await panel.click("button", { text: "Copy picture" });
        await panel.see("Copied.");
        const copied = await page.evaluate(async () => {
            const [item] = await globalThis.navigator.clipboard.read();
            const blob = await item.getType("image/png");
            return Array.from(new Uint8Array(await blob.arrayBuffer()).subarray(0, 8)).join();
        });
        check(copied === PNG, "Copy puts a PNG on the clipboard");
        await panel.click("button", { text: "Close" });
        await panel.see("Share my grade");
        check(errors.length === 0, `no page errors (${errors.join()})`);
    } finally {
        await context.close();
        server.close();
        rmSync(profile, { recursive: true, force: true });
        clearTimeout(watchdog);
    }
}

main().then(
    () => process.exit(0),
    (error) => {
        console.error(error.message);
        process.exit(1);
    },
);
