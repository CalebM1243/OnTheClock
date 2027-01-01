// The Draft class page (issue #2808) with a made-up class, in Chromium at 320, 390 and
// 1440 px: the accessibility and layout checks, how many men fit a first screen with all
// their tests, and that a name opens his player view.
//
//   npm run build:dashboard && node tests/e2e/draft-class.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here. SHOTS=folder also saves
// the pictures there.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const NAMES = [
    "Jeremiah Okafor",
    "Marcus Bellweather",
    "Dante Whitlock Jr.",
    "Tyrese Vandermeer",
    "Caden Alcott",
    "Isaiah Pemberton-Hughes",
    "Jalen Forsythe",
    "Micah Trujillo",
];
const TESTS = ["forty", "bench", "vertical", "broad_jump", "cone", "shuttle"];
const CLASS = {
    year: 2027,
    years: [2027, 2026],
    players: NAMES.map((name, i) => ({
        name,
        position: ["RB", "WR", "WR", "QB", "TE", "RB", "WR", "WR"][i],
        college: "State",
        height: 72,
        weight: 200 + i,
        round: i < 7 ? 1 + Math.floor(i / 6) : null,
        pick: i < 7 ? 4 + 5 * i : null,
        club: i < 7 ? "KAN" : null,
        tests:
            i === 3
                ? []
                : TESTS.map((test, j) => ({
                      test,
                      value: 4.5 + j,
                      betterThan: (i * 17 + j) % 100,
                  })),
        alike: [],
        sleeperId: i < 7 ? String(9000 + i) : null,
        teammates: i < 7 ? ["Old Hand", "Second Man"] : [],
        teammateIds: i < 7 ? ["8001", "8002"] : [],
    })),
};
/** Each screen, and the men whose tests stand whole above the fold and the phone's tab bar. */
const SCREENS = [
    { name: "small phone", device: { ...PHONE, viewport: { width: 320, height: 640 } }, men: 1 },
    { name: "phone", device: { ...PHONE, viewport: { width: 390, height: 664 } }, men: 2 },
    { name: "laptop", device: { viewport: { ...DESKTOP.viewport, height: 800 } }, men: 6 },
];

const wholeMen = () => {
    const tabs = [...document.querySelectorAll("nav")].find(
        (nav) =>
            globalThis.getComputedStyle(nav).position === "fixed" &&
            nav.getBoundingClientRect().top > globalThis.innerHeight / 2,
    );
    const floor = tabs?.getBoundingClientRect().top ?? globalThis.innerHeight;
    return [...document.querySelectorAll(".odc-card")].filter(
        (card) =>
            card.querySelector(".odc-tests, .odc-none").getBoundingClientRect().bottom <= floor,
    ).length;
};

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(join(root, "dist/dashboard"), "/app");
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const { name, device, men } of SCREENS) {
        const context = await browser.newContext({ ...device, serviceWorkers: "block" });
        const page = await context.newPage();
        page.setDefaultTimeout(WAIT);
        await page.route("**/auth/me", (route) =>
            route.fulfill({ json: { google: true, signedIn: false } }),
        );
        await page.route("**/api/**", (route) =>
            route.request().url().includes("/draft-class")
                ? route.fulfill({ json: CLASS })
                : route.fulfill({ status: 404, json: {} }),
        );
        await page.route(/sleepercdn|espncdn/, (route) => route.fulfill({ status: 404 }));
        await page.goto(`${base}/draft-class/`, { waitUntil: "load" });
        await page.getByRole("heading", { name: "Round 1" }).waitFor();
        const fit = await page.evaluate(wholeMen);
        check(fit >= men, `${name}: ${fit} men fit the first screen with their tests`);
        if (process.env.SHOTS) {
            await page.screenshot({ path: join(process.env.SHOTS, `${name}.png`) });
        }
        const problems = await pageProblems(page, null, device);
        check(problems.length === 0, `${name}: nothing wrong ${problems.join("; ")}`);
        const teammate = page.getByRole("button", { name: "Old Hand" }).first();
        await teammate.click();
        await page.getByRole("dialog").waitFor();
        check(true, `${name}: a teammate's name opens his page`);
        // With no class to show, a phone draws the page's title over the words that say so.
        await page.unroute("**/api/**");
        await page.route("**/api/**", (route) =>
            route.fulfill({ json: { year: null, years: [], players: [] } }),
        );
        await page.reload();
        await page.getByText("isn't read yet").waitFor();
        const title = await page.getByRole("heading", { level: 1 }).boundingBox();
        check(title.height > 20, `${name}: an unread class keeps its title`);
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
