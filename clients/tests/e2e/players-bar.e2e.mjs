// Players in the menu and the bottom bar (#3154), on the built pages: a tap opens News, each of
// the six pages marks Players and its own link, all six links stand whole on one line at
// 320 px, Back returns to League, "Find a player" opens his view by keyboard alone and gives
// the focus back, and signed out the sign-in page marks Players too. No league is chosen.
//
//   npm run build:dashboard && node tests/e2e/players-bar.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, pageProblems, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000).unref();

const PAGES = [
    ["today", "News"],
    ["player-stats", "Stats"],
    ["injuries", "Injuries"],
    ["trending", "Trending"],
    ["rankings", "Rankings"],
    ["teams", "Teams"],
];
const NAMES = { players: [["1", "Casey Fielder", "WR", "CIN"]] };

const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}/app`;

/** A page of someone with an access key, or of a stranger. */
async function open(width, colorScheme, key = true) {
    const phone = width < 720;
    const context = await browser.newContext({
        viewport: { width, height: 800 },
        hasTouch: phone,
        colorScheme,
        reducedMotion: "reduce",
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: true, signedIn: false, email: null } }),
    );
    await page.route("**/api/**", (route) =>
        route.request().url().endsWith("/players/names")
            ? route.fulfill({ json: NAMES })
            : route.fulfill({ status: 503, json: { detail: "Not in this test." } }),
    );
    if (key)
        await page.addInitScript(() =>
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
            ),
        );
    return { context, page };
}
const running = (page) =>
    page.waitForFunction(() => document.querySelector("#app [data-boot]") === null);
const marked = (page, nav) => page.locator(`${nav} [aria-current="page"]`).allTextContents();

try {
    for (const [width, scheme] of [
        [320, "dark"],
        [390, "light"],
        [1440, "dark"],
        [1440, "light"],
    ]) {
        const { context, page } = await open(width, scheme);
        const at = `${width} px, ${scheme}`;
        const bar = width < 720 ? ".ot-bar" : ".ot-sitenav";
        await page.goto(`${base}/league/`);
        await running(page);
        await page.locator(bar).getByRole("link", { name: "Players", exact: true }).click();
        await page.waitForURL("**/today/");
        await running(page);
        for (const [folder, label] of PAGES) {
            if (folder !== "today") {
                await page.locator(".ots-pages").getByRole("link", { name: label }).click();
                await page.waitForURL(`**/${folder}/`);
                await running(page);
            }
            const group = await marked(page, bar);
            check(group.join() === "Players", `${at}: ${label} marks Players (${group.join()})`);
            check((await marked(page, ".ots-pages")).join() === label, `${at}: and itself`);
            const row = await page.locator(".ots-pages").evaluate((nav) => ({
                lines: new Set([...nav.children].map((a) => a.getBoundingClientRect().top)).size,
                over: nav.scrollWidth - nav.clientWidth,
            }));
            check(row.lines === 1 && row.over <= 1, `${at}: six links on one line (${label})`);
            check(
                await page.getByRole("button", { name: "Find a player" }).isVisible(),
                `${at}: ${label} has the field`,
            );
        }
        const problems = await pageProblems(page, "body", {
            viewport: { width, height: 800 },
            hasTouch: width < 720,
        });
        check(problems.length === 0, `${at}: nothing wrong on Teams ${problems.join("; ")}`);
        await context.close();
    }

    const { context, page } = await open(390, "dark");
    await page.goto(`${base}/league/`);
    await running(page);
    await page.locator(".ot-bar").getByRole("link", { name: "Players" }).click();
    await page.waitForURL("**/today/");
    await page.goBack();
    await page.waitForURL("**/league/");
    check(true, "Back returns to League");

    await page.goto(`${base}/teams/`);
    await running(page);
    // The keyboard: from the row's last link to the field, into the box, and to the player.
    await page.locator(".ots-pages a").last().focus();
    await page.keyboard.press("Tab");
    const field = page.getByRole("button", { name: "Find a player" });
    check(await field.evaluate((e) => e === document.activeElement), "the field follows the row");
    await page.keyboard.press("Enter");
    await page.getByRole("combobox", { name: "Find a player" }).waitFor();
    await page.keyboard.type("fielder");
    await page.getByRole("option", { name: /Casey Fielder/ }).waitFor();
    await page.keyboard.press("Enter");
    const his = page.locator("dialog.otv[open]");
    await his.waitFor();
    check((await his.textContent()).includes("Casey Fielder"), "his view opens over the page");
    await page.keyboard.press("Escape");
    await his.waitFor({ state: "detached" });
    check(
        await field.evaluate((e) => e === document.activeElement),
        "the field has the focus back",
    );
    check(page.url().includes("/teams/"), "and the page is the same");
    await context.close();

    const stranger = await open(390, "dark", false);
    for (const [folder] of PAGES) {
        await stranger.page.goto(`${base}/${folder}/`);
        await running(stranger.page);
        await stranger.page.locator(".ots-gate").waitFor();
        const group = await marked(stranger.page, ".ot-bar");
        check(group.join() === "Players", `signed out, ${folder} marks Players`);
    }
    await stranger.context.close();
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
