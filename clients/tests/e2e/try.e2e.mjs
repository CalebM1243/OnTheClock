// Trying a draft without an account (issue #1186) in Chromium, on a phone (390 and 320 px)
// and a laptop: four picks and the result on a small made-up pack, once by keyboard alone,
// with a reload and a Back on the way, nothing stored in the browser, and the resting page.
//
//   npm run build:dashboard && node tests/e2e/try.e2e.mjs
//
// Nothing here reaches the internet: every request the page makes is answered here.
import { mkdtempSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { answer } from "./try-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-try-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));

const NARROW = { viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true };

const audit = async (page, what, device) =>
    (await pageProblems(page, null, device)).map((line) => `${what}: ${line}`);

/** A new browser context whose page gets the fixture's answers. */
async function open(browser, device, { off = false } = {}) {
    const context = await browser.newContext(device);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/auth/me", (route) =>
        route.fulfill({
            json: { signedIn: false, google: true, features: off ? [] : ["try_draft"] },
        }),
    );
    await page.route("**/api/v1/try**", (route) => {
        const body = off ? null : answer(new URL(route.request().url()).pathname);
        return body === null
            ? route.fulfill({ status: 404, json: { detail: "Not Found" } })
            : route.fulfill({ json: body });
    });
    return { context, page, errors };
}

const round = (page, n) => page.getByRole("heading", { name: new RegExp(`Round ${n}, pick`) });
const done = (page) => page.getByRole("heading", { name: "Your team is in" });

/** True when the element ends above the bottom of the first screen. */
async function onFirstScreen(page, locator) {
    const box = await locator.boundingBox();
    return box !== null && box.y + box.height <= page.viewportSize().height;
}

async function visit(browser, base, name, device, problems) {
    const { context, page, errors } = await open(browser, device);
    await page.goto(`${base}/app/`);
    await page
        .getByRole("link", { name: /Try a draft now/ })
        .first()
        .click();
    await round(page, 1).waitFor();
    if (device === PHONE) {
        const ours = page.getByRole("button", { name: /^Draft / });
        check(await onFirstScreen(page, ours), `${name}: our pick's button needs no scrolling`);
        const next = page.locator(".try-other").first();
        check(await onFirstScreen(page, next), `${name}: the first other choice needs none`);
    }
    problems.push(...(await audit(page, `${name}, a turn`, device)));
    let presses = 1; // the front page
    for (let turn = 1; turn <= 4; turn += 1) {
        await round(page, turn).waitFor();
        if (turn === 3) {
            await page.reload();
            await round(page, 3).waitFor();
            await page.goBack();
            await round(page, 2).waitFor();
            await page.goForward();
            await round(page, 3).waitFor();
        }
        await page.getByRole("button", { name: /^Draft / }).click();
        presses += 1;
    }
    await done(page).waitFor();
    check(presses === 5, `${name}: five presses from the front page to the result`);
    problems.push(...(await audit(page, `${name}, the result`, device)));
    const words = await page.locator("body").innerText();
    check(!/projected points|\b0 points/i.test(words), `${name}: no stand-in number shows`);
    // Only how far the page was scrolled, for a reload in this tab (site/place.ts).
    const stored = await page.evaluate(
        () =>
            globalThis.localStorage.length +
            Object.keys(globalThis.sessionStorage).filter((key) => key !== "ontheclock.place")
                .length,
    );
    const cookies = await context.cookies();
    check(stored === 0 && cookies.length === 0, `${name}: nothing is kept in the browser`);
    check(errors.length === 0, `${name}: no page errors ${errors.join("; ")}`);
    await context.close();
}

/** Waits until the element holds the keyboard focus; fails with the usual wait if it never does. */
async function focused(page, locator) {
    const handle = await locator.elementHandle();
    await page.waitForFunction((el) => el === document.activeElement, handle, { polling: 10 });
}

/** The whole visit with Tab and Enter only. */
async function byKeyboard(browser, base) {
    const { context, page } = await open(browser, DESKTOP);
    await page.goto(`${base}/app/try/`);
    for (let turn = 1; turn <= 4; turn += 1) {
        await round(page, turn).waitFor();
        // After a pick the page moves the focus to the new turn's heading, a moment after
        // the heading shows. Tabbing before that let the move land between reaching the
        // button and Enter, so Enter fell on the heading and nothing was drafted.
        if (turn > 1) await focused(page, round(page, turn));
        const ours = page.getByRole("button", { name: /^Draft / });
        for (let i = 0; i < 20 && !(await ours.evaluate((b) => b === document.activeElement)); i++)
            await page.keyboard.press("Tab");
        await page.keyboard.press("Enter");
        // Any key skips the other teams' picks.
        await page.getByRole("heading", { name: "The other teams are picking" }).waitFor();
        await page.keyboard.press("Space");
    }
    await done(page).waitFor();
    check(true, "keyboard alone reaches the result");
    await context.close();
}

async function resting(browser, base, problems) {
    const { context, page } = await open(browser, PHONE, { off: true });
    await page.goto(`${base}/app/`);
    await page.getByRole("heading", { name: /Built to help you win/ }).waitFor();
    const offered = await page.getByRole("link", { name: /Try a draft now/ }).count();
    check(offered === 0, "switched off, the front page is unchanged");
    await page.goto(`${base}/app/try/`);
    await page.getByRole("heading", { name: "The quick draft is resting" }).waitFor();
    problems.push(...(await audit(page, "resting", PHONE)));
    check(true, "switched off, the page rests");
    await context.close();
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(site);
const base = `http://127.0.0.1:${server.address().port}`;
const problems = [];
try {
    for (const [name, device] of [
        ["390 px", PHONE],
        ["320 px", NARROW],
        ["laptop", DESKTOP],
    ])
        await visit(browser, base, name, device, problems);
    await byKeyboard(browser, base);
    await resting(browser, base, problems);
    check(problems.length === 0, `layout and accessibility\n${problems.join("\n")}`);
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
