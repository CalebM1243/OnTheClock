// Share on Rivalries and Playoff odds (#1179): the sheet shows a picture made in the page,
// with its buttons in reach on small phones, a phone held sideways and a laptop, and
// leaving out the other team's name takes it out of the picture's words. Back closes the
// sheet, not the page. Nothing is sent anywhere when the sheet opens.
//
//   npm run build:dashboard && node tests/e2e/share-card.e2e.mjs
//
// Made-up league; nothing reaches the internet. Every wait has a limit, and the whole run is
// stopped after two minutes. OTC_SHOTS=<folder> keeps a picture of each sheet.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { WAIT, check, serve } from "./audit.mjs";
import { lineupAdvice, playoffOdds, rivalries } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const phone = (width, height) => ({
    viewport: { width, height },
    hasTouch: true,
    isMobile: true,
});
const DEVICES = [phone(390, 664), phone(320, 568), phone(844, 390), phone(720, 900)];
DEVICES.push({ viewport: { width: 1366, height: 768 } });

const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);

/** The League page on `tab`, signed in, with every request the page makes noted in `asked`. */
async function open(settings, tab, extremes, asked) {
    const page = await browser.newPage({
        ...settings,
        colorScheme: process.env.OTC_COLOR_SCHEME ?? "dark",
        serviceWorkers: "block",
    });
    page.setDefaultTimeout(WAIT);
    page.on("request", (request) => asked.push(`${request.method()} ${request.url()}`));
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        const answer = path.endsWith("/rivalries")
            ? rivalries(extremes)
            : path.endsWith("/playoff-odds")
              ? playoffOdds(extremes)
              : path.endsWith("/lineup")
                ? lineupAdvice()
                : null;
        return route.fulfill({
            status: answer === null ? 503 : 200,
            contentType: "application/json",
            body: JSON.stringify(answer ?? { detail: "Not found" }),
        });
    });
    await page.addInitScript(() => {
        // As on a phone, with a share sheet of its own: the most buttons there can be.
        Object.assign(globalThis.navigator, {
            canShare: () => true,
            share: () => Promise.resolve(),
        });
        const keep = (key, value) => globalThis.localStorage.setItem(key, JSON.stringify(value));
        keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
        keep("ontheclock.league.v1", { leagueId: "900000000000000001", username: "someone" });
    });
    await page.goto(`${base}/league/`);
    const more = { name: "More", exact: true };
    await page.getByRole("group", { name: "Section" }).getByRole("button", more).click();
    await page.getByRole("button", { name: tab, exact: true }).click();
    const share = page.getByRole("button", { name: "Share", exact: true });
    const pick = page.getByLabel("Your team");
    await share.or(pick).first().waitFor();
    if ((await share.count()) === 0) await pick.selectOption({ index: 1 });
    await share.waitFor();
    return page;
}

/** What the open sheet looks like: its size, its picture, and buttons cut off or too small. */
const look = (page) =>
    page.evaluate(() => {
        const sheet = document.querySelector("dialog.ots-cardshare");
        // Where the sheet comes to rest, not where its slide in had got to.
        for (const slide of sheet.getAnimations()) slide.finish();
        const image = sheet.querySelector("img");
        const box = (element) => element.getBoundingClientRect();
        const buttons = [...sheet.querySelectorAll("button, select, label")];
        const { innerWidth, innerHeight } = globalThis;
        return {
            size: `${image.naturalWidth}x${image.naturalHeight}`,
            shown: Math.round(box(image).height),
            top: Math.round(box(sheet).top),
            cut: buttons
                .filter((b) => box(b).bottom > innerHeight + 1 || box(b).right > innerWidth + 1)
                .map((b) => b.textContent),
            small: buttons.filter((b) => box(b).height < 40).map((b) => b.textContent),
            sideways: sheet.scrollWidth - sheet.clientWidth,
            page: document.documentElement.scrollWidth - innerWidth,
        };
    });

async function sheet(settings, tab, extremes) {
    const { width, height } = settings.viewport;
    const at = `${tab} at ${width} x ${height}${extremes ? ", hard names" : ""}`;
    const asked = [];
    const page = await open(settings, tab, extremes, asked);
    asked.length = 0;
    await page.getByRole("button", { name: "Share", exact: true }).click();
    await page.locator("dialog.ots-cardshare img").waitFor();
    const seen = await look(page);
    check(
        seen.size === "1080x1350" &&
            seen.shown >= 150 &&
            seen.top >= 0 &&
            seen.cut.length + seen.small.length === 0 &&
            seen.sideways <= 0 &&
            seen.page <= 0,
        `${at}: the picture and every button are on the screen ${JSON.stringify(seen)}`,
    );
    if (process.env.OTC_SHOTS) {
        const name = `share-${tab.slice(0, 5)}-${width}${extremes ? "-hard" : ""}.png`;
        await page.screenshot({ path: join(process.env.OTC_SHOTS, name) });
    }
    if (tab === "Rivalries" && !extremes) {
        const words = () => page.locator("dialog.ots-cardshare img").getAttribute("alt");
        const rival = await page
            .locator("dialog.ots-cardshare select")
            .evaluate((select) => select.selectedOptions[0].textContent);
        const before = await words();
        await page.getByLabel("Leave out the other team's name").check();
        await page.waitForFunction(
            (was) =>
                ![null, was].includes(
                    document.querySelector("dialog.ots-cardshare img")?.getAttribute("alt") ?? null,
                ),
            before,
        );
        check(
            before.includes(rival) && !(await words()).includes(rival),
            `${at}: the other team's name can be left out`,
        );
    }
    const sent = asked.filter((one) => !/^GET (data:|http:\/\/127\.0\.0\.1)/.test(one));
    check(sent.length === 0, `${at}: opening it sends nothing ${sent.join(", ")}`);
    await page.keyboard.press("Escape");
    await page.locator("dialog.ots-cardshare").waitFor({ state: "detached" });
    // The focus moves a moment after the sheet is gone.
    const back = await page
        .waitForFunction(() => document.activeElement?.textContent === "Share")
        .then(() => true)
        .catch(() => false);
    check(back, `${at}: Escape closes it and focus goes back to the button`);
    const share = page.getByRole("button", { name: "Share", exact: true });
    await share.click();
    await page.locator("dialog.ots-cardshare img").waitFor();
    await page.goBack();
    await page.locator("dialog.ots-cardshare").waitFor({ state: "detached" });
    check(await share.isVisible(), `${at}: Back closes it and leaves the page open`);
    await page.close();
}

try {
    for (const extremes of [false, true])
        for (const tab of ["Rivalries", "Playoff odds"])
            await Promise.all(DEVICES.map((settings) => sheet(settings, tab, extremes)));
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
