// Find on a phone with the keyboard up (#1221): the box and the first matches stay in the
// visible part of the screen, the cursor stays in the box, and a laptop is unchanged.
//
//   npm run build:dashboard && node tests/e2e/find-phone.e2e.mjs [screenshot-dir]
//
// Nothing here reaches the internet. The run is stopped after two minutes.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const shots = process.argv[2];
const WAIT = 20_000;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const TOKEN = "test-token-for-the-find-check";

/** The live draft page on a phone whose keyboard leaves only `height` px, on the clock. */
async function open(browser, base, viewport) {
    const context = await browser.newContext({ viewport, isMobile: true, hasTouch: true });
    context.setDefaultTimeout(WAIT);
    const page = await context.newPage();
    // The key is kept here already: someone with nothing saved opens on the front page.
    await page.addInitScript((token) => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token, draftId: null, slots: {} }),
        );
    }, TOKEN);
    await page.goto(`${base}/`);
    await page.getByLabel("Draft link or number").fill("https://sleeper.com/draft/nfl/123");
    await page.getByLabel("Access key").fill(TOKEN);
    await page.getByRole("button", { name: "Follow the draft" }).click();
    await page.getByText("Which team is yours?").waitFor();
    await page.locator(".otc-picker button").nth(1).click();
    await page.getByLabel("Best pick now").waitFor();
    return page;
}

/** How many rows of the matches lie wholly inside the seen part of the screen. */
const visibleMatches = (page, height) =>
    page.evaluate((limit) => {
        const rows = [
            ...document.querySelectorAll('[role="table"][aria-label^="Matches"] [role="row"]'),
        ]
            .slice(1)
            .filter((row) => row.getBoundingClientRect().height > 0);
        return rows.filter((row) => {
            const box = row.getBoundingClientRect();
            if (box.top < 0 || box.bottom > limit) return false;
            // Really on top at its middle: not clipped by a scrolling panel or covered.
            const at = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
            return at !== null && row.contains(at);
        }).length;
    }, height);

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
});
const { server } = standInServer(recorded, { staticDir: join(root, "dist/dashboard") });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}`;
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const [width, height, want] of [
        [390, 500, 2],
        [320, 400, 1],
    ]) {
        const name = `${width}x${height}`;
        const page = await open(browser, base, { width, height });
        await page.getByRole("button", { name: "Find a player" }).first().click();
        const box = page.locator(".otc-find-input");
        await box.waitFor();
        await box.fill("a");
        check(
            await box.evaluate((input) => input === document.activeElement),
            `${name}: the cursor stays in the box`,
        );
        const seen = await visibleMatches(page, height);
        check(seen >= want, `${name}: ${seen} matches fully visible (wanted ${want})`);
        const order = await page.evaluate(() => {
            const input = document.querySelector(".otc-find-input");
            const card = document.querySelector(".otc-card");
            return Boolean(input.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING);
        });
        check(order, `${name}: the box comes before the best pick for Tab and screen readers`);
        if (shots) await page.screenshot({ path: join(shots, `find-${name}.png`) });
        await page.getByRole("button", { name: "Close" }).click();
        check(
            (await page.locator(".otc-find-input").count()) === 0,
            `${name}: closes from the box itself`,
        );
        await page.context().close();
    }
    {
        const page = await open(browser, base, { width: 1366, height: 768 });
        await page.getByRole("button", { name: "Find a player" }).first().click();
        await page.locator(".otc-find-input").fill("a");
        const below = await page.evaluate(() => {
            const input = document.querySelector(".otc-find-input");
            const card = document.querySelector(".otc-card");
            return Boolean(card.compareDocumentPosition(input) & Node.DOCUMENT_POSITION_FOLLOWING);
        });
        check(below, "1366x768: the box stays under the best pick");
        await page.context().close();
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
