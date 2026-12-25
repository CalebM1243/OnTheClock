// A link opened inside another app (issue #1704), in Chromium: with Instagram's user agent
// the front page, the League page and Account say to open the page in a browser where
// Google's button was; with a phone browser's they are as before.
//
//   npm run build:dashboard && node tests/e2e/in-app.e2e.mjs
//
// Nothing here reaches the internet, and nobody is signed in.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15";
const INSTAGRAM = `${IPHONE} (KHTML, like Gecko) Mobile/15E148 Instagram 350.1.0.0 (iPhone14,5)`;
const SAFARI = `${IPHONE} (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1`;
const TITLE = "Open this page in your browser to sign in";

const root = fileURLToPath(new URL("../..", import.meta.url));
const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;

async function open(userAgent, width, path) {
    const context = await browser.newContext({
        ...PHONE,
        viewport: { width, height: 800 },
        userAgent,
        permissions: ["clipboard-read", "clipboard-write"],
    });
    const page = await context.newPage();
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", (route) =>
        route.fulfill({ status: 401, json: { detail: "no key" } }),
    );
    await page.goto(`${base}${path}`, { waitUntil: "load" });
    return { context, page };
}

const start = (page) => page.getByRole("button", { name: "Sign in and start" }).click();

const sideways = (page) =>
    page.evaluate(() => globalThis.document.documentElement.scrollWidth - globalThis.innerWidth);

try {
    for (const path of ["/", "/league/", "/account/", "/practice/"]) {
        const inside = await open(INSTAGRAM, 320, path);
        const { page } = inside;
        // Practice asks for the sign-in once Start is pressed.
        if (path === "/practice/") await start(page);
        await page.getByText(TITLE).first().waitFor({ timeout: WAIT });
        check(
            (await page.locator("a.otd-google, a.otf-primary[href*=google]").count()) === 0,
            `${path}: no Google button inside another app`,
        );
        check((await sideways(page)) <= 0, `${path}: nothing scrolls sideways at 320 px`);
        await page.getByRole("button", { name: "Copy the link" }).first().click();
        await page.getByText("Copied. Paste it in Safari or Chrome.").waitFor({ timeout: WAIT });
        const copied = await page.evaluate(() => globalThis.navigator.clipboard.readText());
        check(copied === `${base}${path}`, `${path}: the copied link is this page (${copied})`);
        const anyway = page.locator(".otd-inapp-anyway").first();
        const box = await anyway.boundingBox();
        check(box !== null && box.height >= 44, `${path}: "Try signing in anyway" is big enough`);
        await inside.context.close();

        const usual = await open(SAFARI, 320, path);
        const sign = usual.page.locator("a.otd-google, a.otf-primary[href*=google]");
        if (path === "/practice/") await start(usual.page);
        await sign.first().waitFor({ timeout: WAIT });
        check(
            (await usual.page.getByText(TITLE).count()) === 0,
            `${path}: a browser sees the page as before`,
        );
        await usual.context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
