/**
 * The score stays in sight (issue #1965): on a phone, once the matchup card has scrolled away
 * on Lineup and on Both lineups, a slim bar under the tabs says it. Nothing in the page moves
 * when it comes, a jump stops below it, and a tap on it goes back to the card.
 *
 *   npm run build:dashboard && node tests/e2e/score-pin.e2e.mjs
 *
 * OTC_SHOTS=<folder> also saves pictures. Nothing reaches the internet.
 */
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { bothLineups, lineupAdvice } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after a minute and a half, giving up");
    process.exit(2);
}, 90_000);

const json = (route, body) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });

/** Games under way. */
const advice = () => ({
    ...lineupAdvice(false),
    oddsSet: 0.75,
    oddsBest: 0.75,
    live: {
        points: 85.8,
        opponentPoints: 36.6,
        left: 3,
        opponentLeft: 2,
        rough: true,
        unscored: false,
        ended: false,
        known: true,
        asOf: null,
    },
});

async function open(browser, base, width, height, scheme) {
    const context = await browser.newContext({
        viewport: { width, height },
        deviceScaleFactor: SHOTS ? 2 : 1,
        hasTouch: true,
        isMobile: true,
        colorScheme: scheme,
        reducedMotion: "reduce",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10_000);
    await page.route("https://sleepercdn.com/**", (route) => route.abort());
    await page.route("https://a.espncdn.com/**", (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/lineup")) return json(route, advice());
        if (path.endsWith("/matchup")) return json(route, bothLineups());
        return route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
    });
    await page.addInitScript(() => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        store.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
        );
    });
    await page.goto(`${base}/league/#lineup`);
    await page.locator(".otl-match").first().waitFor();
    return { context, page };
}

const scrollTo = (page, y) => page.evaluate((to) => globalThis.scrollTo(0, to), y);
const tall = (page) => page.evaluate(() => globalThis.document.documentElement.scrollHeight);

/** The bar on the page now in front: hidden at the top, shown once the card is gone. */
async function pinned(page, where, name) {
    const bar = page.locator(".otl-pinbar:visible");
    await scrollTo(page, 0);
    await page.waitForTimeout(300);
    check((await bar.count()) === 0, `${where}: no bar while the card is on screen`);
    const before = await tall(page);
    await scrollTo(page, 100_000);
    await bar.waitFor();
    check((await tall(page)) === before, `${where}: the page is no taller with the bar`);
    const at = await page.evaluate(() => {
        const box = (selector) =>
            [...globalThis.document.querySelectorAll(selector)]
                .map((el) => el.getBoundingClientRect())
                .find((rect) => rect.height > 0);
        return { tabs: box(".otl-stick"), bar: box(".otl-pinbar") };
    });
    check(
        Math.abs(at.bar.top - at.tabs.bottom) <= 1,
        `${where}: the bar is right under the tabs (${at.bar.top} and ${at.tabs.bottom})`,
    );
    const said = (await bar.innerText()).replace(/\s+/g, " ");
    check(/85\.8 to 36\.6.*75%/.test(said), `${where}: it says the score and the chance (${said})`);
    const wide = await bar.evaluate((el) => el.scrollWidth - el.clientWidth);
    check(wide <= 0, `${where}: all of it fits (${wide} px past)`);
    if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`) });
    // A jump to a card stops under the bar.
    const below = await page.evaluate(async () => {
        const rows = [...globalThis.document.querySelectorAll(".ots-card")].filter(
            (el) => el.getBoundingClientRect().height > 0,
        );
        rows[1].scrollIntoView({ block: "start" });
        await new Promise((done) => setTimeout(done, 200));
        const pin = [...globalThis.document.querySelectorAll(".otl-pinbar")].find(
            (el) => el.getBoundingClientRect().height > 0,
        );
        return rows[1].getBoundingClientRect().top - (pin?.getBoundingClientRect().bottom ?? 0);
    });
    check(below >= 0, `${where}: a jump stops below the bar (${below} px)`);
    await scrollTo(page, 100_000);
    await bar.waitFor();
    await bar.click();
    await bar.waitFor({ state: "detached" });
    check(true, `${where}: a tap on it goes back to the card`);
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    if (SHOTS) mkdirSync(SHOTS, { recursive: true });
    try {
        for (const [width, height, scheme] of [
            [390, 664, "dark"],
            [390, 664, "light"],
            [320, 568, "dark"],
        ]) {
            const { context, page } = await open(browser, base, width, height, scheme);
            await pinned(page, `lineup ${width} ${scheme}`, `lineup-${width}-${scheme}`);
            await scrollTo(page, 0);
            await page.getByRole("button", { name: "See both lineups" }).first().click();
            await page.locator(".otvs-table").first().waitFor();
            await pinned(page, `both ${width} ${scheme}`, `both-${width}-${scheme}`);
            await context.close();
        }
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();
