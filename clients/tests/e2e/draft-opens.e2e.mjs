// The Draft page as it opens (issue #1498), in Chromium at 390 px, looked at on every frame:
// a signed-in person is never shown an "Access key" field while the server is still saying
// who they are, and for a signed-out person who was here signed in before or not, the
// sign-in button does not push the Follow button far.
//
//   npm run build:dashboard && node tests/e2e/draft-opens.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const KEY_LABEL = "Access key";

/** Runs in the page before its own scripts: looks at what each frame shows. */
function watch() {
    const seen = (globalThis.seen = { keyFrames: 0, frames: 0 });
    const look = () => {
        seen.frames += 1;
        const field = [...globalThis.document.querySelectorAll("label")].find((label) =>
            label.textContent.startsWith("Access key"),
        );
        if (field?.checkVisibility?.()) seen.keyFrames += 1;
        globalThis.requestAnimationFrame(look);
    };
    globalThis.requestAnimationFrame(look);
}

async function open(browser, me, saved) {
    const context = await browser.newContext({ ...PHONE, serviceWorkers: "block" });
    const page = await context.newPage();
    let answered = false;
    await page.route("**/auth/me", async (route) => {
        await new Promise((done) => setTimeout(done, 600));
        answered = true;
        await route.fulfill({ json: me });
    });
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        return route.fulfill({ json: [] });
    });
    // Something kept here: with nothing at all, a visitor gets the front page instead.
    await page.addInitScript(([key, value]) => globalThis.localStorage.setItem(key, value), saved);
    await page.addInitScript(watch);
    return { context, page, answered: () => answered };
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    // Signed in: ten openings, the first with a cold cache.
    const signedIn = await open(
        browser,
        {
            google: true,
            signedIn: true,
            email: "me@example.com",
        },
        ["ontheclock.front.signedin.v1", "1"],
    );
    const totals = { keyFrames: 0, frames: 0 };
    for (let n = 0; n < 10; n++) {
        await signedIn.page.goto(`${base}/`, { waitUntil: "load" });
        // Signed in, the page names nobody (Account does, #1832): its last links say it is up.
        await signedIn.page
            .getByRole("link", { name: "Get ready for a draft" })
            .waitFor({ timeout: WAIT });
        await signedIn.page.waitForTimeout(700); // past the answer about who is here
        const now = await signedIn.page.evaluate(() => globalThis.seen);
        totals.keyFrames += now.keyFrames;
        totals.frames += now.frames;
    }
    check(totals.frames > 100, "frames seen");
    check(totals.keyFrames === 0, `signed in: no frame with "${KEY_LABEL}" (${totals.keyFrames})`);
    await signedIn.context.close();

    // Signed out: the button comes by itself, into a place kept for it.
    for (const google of [true, false]) {
        const league = JSON.stringify({ leagueId: "1180000000000000002", username: "me" });
        const me = { google, signedIn: false, email: null };
        const out = await open(browser, me, ["ontheclock.league.v1", league]);
        await out.page.goto(`${base}/`, { waitUntil: "load" });
        const follow = out.page.getByRole("button", { name: "Follow the draft" });
        await follow.waitFor({ timeout: WAIT });
        const before = (await follow.boundingBox()).y;
        check(!out.answered(), "signed out: looked before the answer came");
        const way = google
            ? out.page.getByRole("link", { name: "Sign in with Google" })
            : out.page.getByLabel(KEY_LABEL);
        await way.waitFor({ timeout: WAIT });
        const moved = (await follow.boundingBox()).y - before;
        // The place kept fits Google's button, so it is never pushed down. Without Google (the
        // live server today) the shorter key field leaves it to move up about 40 px: only for a
        // signed-out person who has a league saved here or followed a link.
        check(
            google ? Math.abs(moved) <= 8 : moved <= 8,
            `signed out${google ? "" : ", no Google"}: the Follow button isn't pushed down (${moved} px)`,
        );
        await out.context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
