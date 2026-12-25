// Takes the user guide's pictures (src/dashboard/guide/img/) from the demo, the
// dashboard and the extension's settings page, on made-up data. Run it after a change
// that alters how they look (npm run pictures retakes the store's too):
//
//     npm run build && npm run guide:screenshots
//
// Needs the built demo, dashboard and extension, and Chromium (as for npm run test:e2e;
// OTC_CHROMIUM names a browser binary). Never run in CI: the pictures are checked in.
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "../tests/e2e/server.mjs";
import { hideResearch } from "./no-research.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "src", "dashboard", "guide", "img");
const executablePath = process.env.OTC_CHROMIUM;
const launch = executablePath ? { executablePath } : {};
const WAIT = 20_000;
/** Every picture is taken in the dark colors, so they match each other on either page. */
const LOOK = { deviceScaleFactor: 2, colorScheme: "dark" };

/** Pictures of the panel in the demo: [file, demo state, tab]. */
const PANEL_SHOTS = [
    ["panel-choose-team.png", "picker", "advice"],
    ["panel-advice.png", "mine", "advice"],
    ["panel-who-lasts.png", "mine", "odds"],
    ["panel-opponents.png", "mine", "opponents"],
];

async function listen(server) {
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    return `http://127.0.0.1:${server.address().port}`;
}

async function panelShots(browser) {
    const { server } = standInServer([], { staticDir: join(root, "dist", "demo") });
    const base = await listen(server);
    try {
        const page = await browser.newPage({
            viewport: { width: 1280, height: 860 },
            ...LOOK,
        });
        for (const [file, state, tab] of PANEL_SHOTS) {
            await page.goto(`${base}/index.html?state=${state}&tab=${tab}&frozen=1`);
            await page.locator("#overlay [data-testid=otc-panel]").waitFor({ timeout: WAIT });
            await hideResearch(page);
            await page.waitForTimeout(300);
            await page.locator("#overlay").screenshot({ path: join(out, file) });
            console.log(`wrote ${file}`);
        }
        await page.close();
    } finally {
        server.close();
    }
}

async function phoneShot(browser) {
    const { server } = standInServer([], { staticDir: join(root, "dist", "dashboard") });
    const base = await listen(server);
    try {
        const page = await browser.newPage({
            viewport: { width: 390, height: 700 },
            ...LOOK,
        });
        // Someone signed in: a stranger gets the front page here.
        await page.route(/\/(api\/v1|auth)\//, (route) =>
            route.request().url().endsWith("/auth/me")
                ? route.fulfill({
                      json: { signedIn: true, google: true, email: "you@example.com" },
                  })
                : route.fulfill({ status: 404, json: {} }),
        );
        await page.goto(`${base}/`);
        await page.getByRole("button", { name: "Follow the draft" }).waitFor({ timeout: WAIT });
        await page.screenshot({ path: join(out, "phone-setup.png") });
        console.log("wrote phone-setup.png");
        await page.close();
    } finally {
        server.close();
    }
}

async function settingsShot() {
    const extension = join(root, "dist", "extension");
    const profile = mkdtempSync(join(tmpdir(), "ontheclock-shots-"));
    const context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...launch,
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 420, height: 720 },
        ...LOOK,
    });
    try {
        const isSettings = (p) => p.url().includes("/options.html");
        for (let i = 0; !context.pages().some(isSettings) && i < 400; i += 1)
            await new Promise((resolve) => setTimeout(resolve, 50));
        const page = context.pages().find(isSettings);
        if (page === undefined) throw new Error("the settings page did not open on install");
        await page.getByText("Welcome to Handcuff").waitFor({ timeout: WAIT });
        await page.screenshot({ path: join(out, "settings-welcome.png") });
        console.log("wrote settings-welcome.png");
    } finally {
        await context.close();
        rmSync(profile, { recursive: true, force: true });
    }
}

const browser = await chromium.launch(launch);
try {
    await panelShots(browser);
    await phoneShot(browser);
} finally {
    await browser.close();
}
await settingsShot();
