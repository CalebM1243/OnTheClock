// What a screen reader is told, and how far the keyboard has to go (#1209): a turn (the panel
// open and folded), a League page that loads and one that fails each give one message, and at
// the start of a turn the recommended pick is a few Tab presses away.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/announce.e2e.mjs
//
// Loading lines that are born with their words are not counted: screen readers mostly skip
// those, and they are drawn for the eye. An alert is read however it arrives. Practice's own
// Tab budget is practice-keyboard.e2e.mjs's, the problem report's line problem.e2e.mjs's.
// Nothing reaches the internet. Every wait has a limit and the run stops after two minutes.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, WAIT, check, serve } from "./audit.mjs";
import { heard, listen } from "./live-log.mjs";
import { remember } from "./league-answers.mjs";
import { answers, openTab } from "./screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** Tabs from the top of the panel to the recommended pick: 4 measured, with a little room. */
const PANEL_TABS = 6;

const words = (messages) =>
    JSON.stringify(messages.map((one) => (one.born ? `${one.words} (a new line)` : one.words)));
/** Messages a screen reader gets: from a line that was there, or an alert. */
const told = (messages) => messages.filter((one) => !one.born || one.alert);

async function opened(browser) {
    const page = await browser.newPage(DESKTOP);
    page.setDefaultTimeout(WAIT);
    await listen(page);
    return page;
}

/** The demo's draft, a pick at a time, until it is our turn; what that pick said. */
async function turn(browser, base, folded) {
    const page = await opened(browser);
    await page.goto(`${base}/index.html?state=waiting`);
    await page.locator(".otc").first().waitFor();
    if (folded) await page.getByRole("button", { name: "Collapse panel" }).click();
    let messages = [];
    for (let picks = 0; picks < 20; picks += 1) {
        await heard(page);
        await page.locator("#next").click();
        messages = await heard(page);
        if (messages.some((one) => one.words.includes("on the clock"))) break;
    }
    const all = told(messages);
    check(
        all.length === 1 && messages.length === 1 && all[0].words.includes("Best pick:"),
        `a turn, panel ${folded ? "folded" : "open"}, is one message with the pick: ${words(messages)}`,
    );
    if (!folded) {
        await page.locator("#overlay button").first().focus();
        let tabs = 0;
        for (; tabs <= PANEL_TABS; tabs += 1) {
            if (await page.evaluate(() => document.activeElement?.querySelector(".otc-best")))
                break;
            await page.keyboard.press("Tab");
        }
        check(tabs <= PANEL_TABS, `the recommended pick is ${tabs} Tabs from the panel's top`);
    }
    await page.close();
}

/** A League page asked for from More: it loads, or its answer fails. */
async function leaguePage(browser, base, fails) {
    const page = await opened(browser);
    await answers(page);
    if (fails)
        await page.route("**/api/v1/sleeper/leagues/*/power**", (route) =>
            route.fulfill({ status: 503, json: { detail: "Not in this test." } }),
        );
    await page.goto(`${base}/app/league/`);
    await remember(page);
    await openTab(page, "More");
    await page.waitForLoadState("networkidle");
    await heard(page);
    await openTab(page, "Power rankings");
    await (
        fails
            ? page.getByRole("alert")
            : page.locator("[data-ready-line]", { hasText: "Power rankings ready" })
    )
        .first()
        // Never said: the check below then shows what was.
        .waitFor({ timeout: 5_000 })
        .catch(() => null);
    await page.waitForLoadState("networkidle");
    const messages = await heard(page);
    const all = told(messages);
    check(
        all.length === 1 && (fails ? all[0].alert : all[0].words === "Power rankings ready"),
        `a League page that ${fails ? "fails" : "loads"} is one message: ${words(messages)}`,
    );
    await page.close();
}

async function main() {
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"), "/app");
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const panel = `http://127.0.0.1:${demo.address().port}`;
        const site = `http://127.0.0.1:${dashboard.address().port}`;
        await turn(browser, panel, false);
        await turn(browser, panel, true);
        await leaguePage(browser, site, false);
        await leaguePage(browser, site, true);
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
