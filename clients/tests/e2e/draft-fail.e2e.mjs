// The Draft page when it can't read the person's league (issue #1548), in Chromium at 390 px:
// it says what failed, offers "Try again", and doesn't ask someone who was signed in for a key.
//
//   npm run build:dashboard && node tests/e2e/draft-fail.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here. SHOTS=folder also saves
// the pictures there.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const BLOCK = "We couldn't load your draft.";
const SIGNED_IN = { google: true, signedIn: true, email: "me@example.com" };
const KEPT = {
    "ontheclock.front.signedin.v1": "1",
    "ontheclock.league.v1": JSON.stringify({ leagueId: "1180000000000000002", username: "me" }),
};

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    // "all": the sign-in check fails too. "reads": only the league's read does.
    for (const down of ["all", "reads"]) {
        let failing = down;
        const context = await browser.newContext({ ...PHONE, serviceWorkers: "block" });
        const page = await context.newPage();
        const fail = (route) => route.fulfill({ status: 500, body: "" });
        await page.route("**/auth/me", (route) =>
            failing === "all" ? fail(route) : route.fulfill({ json: SIGNED_IN }),
        );
        await page.route("**/api/**", (route) => {
            if (failing !== "") return fail(route);
            const url = route.request().url();
            if (url.includes("/format")) {
                return route.fulfill({
                    json: { status: "pre_draft", draftId: "900002", name: "Office League" },
                });
            }
            if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
            return route.fulfill({ json: [] });
        });
        await page.addInitScript((entries) => {
            for (const [key, value] of Object.entries(entries)) {
                globalThis.localStorage.setItem(key, value);
            }
        }, KEPT);
        await page.goto(`${base}/`, { waitUntil: "load" });
        await page.getByText(BLOCK).waitFor({ timeout: WAIT });
        check(!(await page.getByLabel("Access key").isVisible()), `${down}: no key box`);
        if (process.env.SHOTS) {
            await page.screenshot({ path: join(process.env.SHOTS, `${down}.png`) });
        }
        failing = "";
        await page.getByRole("button", { name: "Try again" }).click();
        await page
            .getByRole("button", { name: "Follow Office League's draft" })
            .waitFor({ timeout: WAIT });
        check((await page.getByText(BLOCK).count()) === 0, `${down}: "Try again" reads again`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
