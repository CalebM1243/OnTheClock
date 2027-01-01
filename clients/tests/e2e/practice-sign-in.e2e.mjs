// Practice, signed out (issue #1130), in Chromium at 390 px: the choices made before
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
        // Sent back by the page, not by a 302: Safari's engine can't answer with a redirect.
        const back = `<meta http-equiv="refresh" content="0; url=${base}/practice/">`;
        return route.fulfill({ contentType: "text/html", body: back });
    });
    await page.route("**/api/v1/practice**", (route) => {
        const request = route.request();
        if (request.method() === "POST") {
            state.starts.push(JSON.parse(request.postData() ?? "{}"));
            return route.fulfill({ status: 500, json: { detail: "stopped here" } });
        }
        return route.fulfill({ json: [] });
    });
    // The league's settings are "Your league"'s, which the browser keeps; the form keeps
    // who makes the picks.
    await page.goto(`${base}/practice/`, { waitUntil: "load" });
    await page.evaluate(() =>
        globalThis.localStorage.setItem(
            "ontheclock.setup.v1",
            JSON.stringify({ teams: 10, slot: 7, scoring: "half" }),
        ),
    );
    await page.reload();
    await page.getByRole("button", { name: "Sign in and start" }).waitFor({ timeout: WAIT });
    await page.getByRole("radio", { name: "I enter every pick" }).check();
    check(
        (await layoutProblems(page, ".otp-setup", PHONE.viewport.width)).length === 0,
        "nothing wider than the screen",
    );
    await page.getByRole("button", { name: "Sign in and start" }).click();
    await page.getByRole("button", { name: "Start the practice draft" }).waitFor({ timeout: WAIT });
    check(state.starts.length === 0, "signing in starts no draft by itself");
    check(
        await page.getByRole("radio", { name: "I enter every pick" }).isChecked(),
        "after sign-in: still entering every pick",
    );
    await page.getByRole("button", { name: "Start the practice draft" }).click();
    await page.getByRole("alert").waitFor({ timeout: WAIT });
    check(
        state.starts.length === 1 &&
            state.starts[0].teams === 10 &&
            state.starts[0].slot === 7 &&
            state.starts[0].scoring === "half" &&
            state.starts[0].mode === "byHand",
        "one press starts it with the same settings",
        JSON.stringify(state.starts),
    );
    await context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
