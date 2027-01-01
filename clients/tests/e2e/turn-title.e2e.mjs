// The browser tab says it's your pick (#1346), on the built dashboard in a real Chromium:
// with the page in a background tab, the title changes within 2 seconds of the pick before
// ours, and the "Tell me when I'm up" menu is beside the clock, off until turned on.
//
//   npm run build:dashboard && node tests/e2e/turn-title.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes whatever happens.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
// The recording's first moment (team 1 on the clock) and its second (team 2, ours).
const before = recorded.slice(0, 3);
const ours = recorded.slice(3, 6);
const WAIT = 20_000;

const check = (ok, what) => {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
};

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const { server, hellos, push } = standInServer(before, { staticDir: dashboard });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const url = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({
        headless: true,
        ...(executablePath ? { executablePath } : {}),
    });
    try {
        const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
        context.setDefaultTimeout(WAIT);
        await context.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({
                    token: "e2e-token-0123456789",
                    draftId: "123",
                    slots: { 123: 2 },
                }),
            );
        });
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (e) => errors.push(e.message));
        await page.goto(`${url}/?draft=123`);
        await page.getByTestId("otc-panel").getByText("You're up next").waitFor();
        check((await page.title()) === "1 pick away - Handcuff", "one pick away is in the title");

        const bell = page.getByLabel("Tell me when I'm up").first();
        await bell.click();
        const sound = page.getByRole("checkbox", { name: "Sound" });
        check(!(await sound.isChecked()), "sound is off until turned on");
        await sound.check();
        check(await sound.isChecked(), "turning sound on keeps it on");
        check(
            await page.evaluate(
                () => document.documentElement.scrollWidth <= globalThis.innerWidth,
            ),
            "no sideways scroll with the menu open",
        );
        await bell.click();

        const other = await context.newPage();
        await other.goto("about:blank");
        await other.bringToFront();
        const sent = Date.now();
        push(ours);
        await page.waitForFunction(() => document.title.startsWith("Your pick!"), null, {
            polling: 100,
            timeout: 2000,
        });
        check(Date.now() - sent < 2000, "in a background tab the title changes within 2 s");
        check(hellos.length === 1, "on one connection");
        check(errors.length === 0, `no errors in the page (${errors.join("; ") || "none"})`);
    } finally {
        await browser.close();
        server.close();
    }
}

const stop = setTimeout(() => {
    console.error("e2e: timed out");
    process.exit(1);
}, 120_000);
main()
    .then(() => {
        console.log("e2e: passed");
        clearTimeout(stop);
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
