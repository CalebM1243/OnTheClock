// Practice, signed out (issue #1130), in Chromium at 390 px: the settings chosen before
// signing in are there after it, the button says "Sign in and start" until then, and one
// press after sign-in starts the draft (it never starts from the page load).
//
//   npm run build:dashboard && node tests/e2e/practice-sign-in.e2e.mjs
//
// Nothing here reaches the internet: Google's page is a redirect answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, layoutProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const state = { signedIn: false, starts: [] };
try {
    const context = await browser.newContext({ ...PHONE, locale: "en-US" });
    const page = await context.newPage();
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: state.signedIn, email: null } }),
    );
    await page.route("**/auth/google/start**", (route) => {
        state.signedIn = true;
        return route.fulfill({ status: 302, headers: { location: `${base}/practice/` } });
    });
    await page.route("**/api/v1/practice**", (route) => {
        const request = route.request();
        if (request.method() === "POST") {
            if (!state.signedIn) return route.fulfill({ status: 401, json: { detail: "no" } });
            state.starts.push(JSON.parse(request.postData() ?? "{}"));
            return route.fulfill({ status: 500, json: { detail: "stopped here" } });
        }
        return route.fulfill({ json: [] });
    });
    await page.goto(`${base}/practice/`, { waitUntil: "load" });
    await page.getByRole("button", { name: "Sign in and start" }).waitFor({ timeout: WAIT });
    await page.getByRole("button", { name: "Change" }).click();
    await page.getByLabel("Teams", { exact: true }).fill("10");
    await page.getByLabel("Your draft spot").fill("7");
    await page.getByLabel("Scoring").selectOption("half");
    await page.getByRole("button", { name: "Done" }).click();
    check(
        (await layoutProblems(page, ".otp-setup", PHONE.viewport.width)).length === 0,
        "nothing wider than the screen",
    );
    await page.getByRole("button", { name: "Sign in and start" }).click();
    await page.getByRole("link", { name: "Sign in with Google" }).click();
    await page.getByRole("button", { name: "Start the practice draft" }).waitFor({ timeout: WAIT });
    check(state.starts.length === 0, "signing in starts no draft by itself");
    await page.getByRole("button", { name: "Change" }).click();
    check(
        (await page.getByLabel("Teams", { exact: true }).inputValue()) === "10",
        "after sign-in: 10 teams",
    );
    check((await page.getByLabel("Your draft spot").inputValue()) === "7", "after sign-in: pick 7");
    check((await page.getByLabel("Scoring").inputValue()) === "half", "after sign-in: half PPR");
    await page.getByRole("button", { name: "Start the practice draft" }).click();
    await page.getByRole("alert").waitFor({ timeout: WAIT });
    check(
        state.starts.length === 1 &&
            state.starts[0].teams === 10 &&
            state.starts[0].slot === 7 &&
            state.starts[0].scoring === "half",
        "one press starts it with the same settings",
        JSON.stringify(state.starts),
    );
    await context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
