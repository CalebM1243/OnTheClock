// The Chrome Web Store's pictures (clients/store/): five 1280 x 800 screenshots and the two
// promo tiles. Four screenshots are the real panel on the demo's made-up drafts; the fifth is
// the League page on the guide's made-up league, in light mode so both looks are seen.
// Run it after a change that alters how those look (npm run pictures retakes the Guide's too):
//
//     npm run build && npm run store:images
//
// Needs the built demo and dashboard, and Chromium (as for npm run test:e2e; OTC_CHROMIUM
// names a browser binary). Never run in CI: the pictures are checked in. No player photos or
// team logos may appear in the store, so every request off this computer is blocked and the
// app draws its initials instead.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { serve } from "../tests/e2e/audit.mjs";
import { standInServer } from "../tests/e2e/server.mjs";
import { GUIDE_NOW, guideLineup, guideWaivers } from "./guide-league.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "store");
const executablePath = process.env.OTC_CHROMIUM;
const WAIT = 20_000;
const LEAGUE = "1190000000000000001";

/** [file, demo state, tab, headline, line under it, what to leave out of the panel]. */
export const SHOTS = [
    [
        "screenshot-1-advice.png",
        "mine",
        "advice",
        "Know who to take now",
        "The pick that adds the most to your team, with the reasons, beside your draft board.",
        // Research notes are only made up in the demo; no research run is live.
        ".otc-why",
    ],
    [
        "screenshot-2-who-lasts.png",
        "mine",
        "odds",
        "And who can wait",
        "Each player's chance to still be there at your next pick, from how this room drafts.",
        "",
    ],
    [
        "screenshot-3-auction.png",
        "auction",
        "advice",
        "Know when to stop bidding",
        "In auction drafts: what each player is worth to your team, in dollars.",
        ".otc-why",
    ],
    [
        "screenshot-4-report.png",
        "report",
        "report",
        "See how your draft went",
        "A grade, a power ranking and your season odds when the draft ends.",
        // The demo's finished draft keeps a half-filled team bar.
        ".otc-foot",
    ],
];
const WEEK = [
    "screenshot-5-this-week.png",
    "Then it helps all season",
    "On the web and your phone: your matchup, your best lineup and what to do next.",
];

const asData = (path, type) =>
    `data:${type};base64,${readFileSync(join(root, path)).toString("base64")}`;
const png = (buffer) => `data:image/png;base64,${buffer.toString("base64")}`;

// The app's dark mode: warm brown, cream text, sparing amber, condensed headings.
const BROWN = "#1a1210";
const CREAM = "#f8f1e6";
const MUTED = "#cdbfae";
const AMBER = "#ffb224";

function style(width, height) {
    const face = (weight) =>
        `@font-face { font-family: Head; font-weight: ${weight}; src: url(${asData(`src/dashboard/public/fonts/barlow-condensed-${weight}-v1.woff2`, "font/woff2")}) format("woff2"); }`;
    return `${face(600)} ${face(700)}
      html, body { margin: 0; width: ${width}px; height: ${height}px; overflow: hidden; }
      body { position: relative; background: radial-gradient(circle at 12% 20%, #3a2710 0%, ${BROWN} 58%); color: ${CREAM}; font-family: Inter, system-ui, "Segoe UI", Roboto, sans-serif; }
      h1, .name { font-family: Head, sans-serif; font-weight: 700; margin: 0; }
      p { margin: 0; }
      .brand { display: flex; align-items: center; }
      .at { position: absolute; }`;
}

/** The logo's mark. Not the store icon: its tile is the color of these pictures, so only the
 * empty space around the mark would show. */
const MARK = asData("src/dashboard/public/handcuff-mark.svg", "image/svg+xml");
const brand = (size) =>
    `<div class="brand" style="gap:${size * 0.3}px"><img src="${MARK}" width="${size * 1.1}" height="${size * 1.1}" alt=""><span class="name" style="font-size:${size}px">Handcuff</span></div>`;

function shotPage(headline, line, picture) {
    return `<!doctype html><style>${style(1280, 800)}
      h1 { font-size: 96px; line-height: 1; text-wrap: balance; }
      p { font-size: 30px; line-height: 1.4; color: ${MUTED}; margin-top: 28px; max-width: 540px; text-wrap: balance; }
      .picture { position: absolute; right: 80px; top: 50%; transform: translateY(-50%); border-radius: 18px; box-shadow: 0 0 0 1px #5e473a, 0 24px 70px rgba(0,0,0,.6); }
    </style>
    <div class="at" style="left:80px;top:56px">${brand(40)}</div>
    <div class="at" style="left:80px;top:250px;width:600px"><h1>${headline}</h1><p>${line}</p></div>
    <img class="picture" src="${picture}" alt="">`;
}

const smallPage = () => `<!doctype html><style>${style(440, 280)}
      body { display: flex; flex-direction: column; align-items: center; justify-content: center; }
      p { font-size: 26px; font-weight: 600; color: ${AMBER}; margin-top: 14px; }
    </style>${brand(68)}<p>Fantasy football helper</p>`;

const marqueePage = (card, report) => `<!doctype html><style>${style(1400, 560)}
      p { font-family: Head, sans-serif; font-weight: 600; font-size: 56px; line-height: 1.05; color: ${AMBER}; margin-top: 28px; max-width: 520px; text-wrap: balance; }
      .cut { position: absolute; width: 360px; height: 480px; top: 40px; overflow: hidden; border-radius: 18px; box-shadow: 0 0 0 1px #443229; }
      .cut img { display: block; width: 360px; }
    </style>
    <div class="at" style="left:80px;top:140px">${brand(96)}<p>Built to help you win your league</p></div>
    <div class="cut" style="left:620px"><img src="${card}" alt=""></div>
    <div class="cut" style="left:1004px"><img src="${report}" alt=""></div>`;

/** The League page's "This week" on a phone, over a made-up league. */
async function week(browser, base) {
    const page = await browser.newPage({
        // Tall enough that the second job is whole above the bar at the foot.
        viewport: { width: 390, height: 768 },
        deviceScaleFactor: 1,
        isMobile: true,
        hasTouch: true,
        colorScheme: "light",
        // Kickoffs read the same on every machine that runs this.
        timezoneId: "America/New_York",
    });
    page.setDefaultTimeout(WAIT);
    // The made-up league's own Tuesday, so nothing on the page reads as days old.
    await page.clock.setFixedTime(new Date(GUIDE_NOW));
    const json = (route, body, status = 200) =>
        route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    await page.route(
        (url) => url.hostname !== "127.0.0.1",
        (route) => route.abort(),
    );
    await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/lineup")) return json(route, guideLineup());
        if (path.endsWith("/waivers")) return json(route, guideWaivers());
        if (path.includes("/sleeper/users/"))
            return json(route, [
                { leagueId: LEAGUE, name: "Lakeside League", teams: 12, guillotine: false },
            ]);
        return json(route, { detail: "Not in these pictures." }, 404);
    });
    await page.goto(`${base}/league/`);
    await page.evaluate((league) => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        store.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: league, username: "yourname" }),
        );
    }, LEAGUE);
    await page.reload();
    await page.locator(".otl-match").first().waitFor();
    await page.waitForTimeout(1500);
    const picture = await page.screenshot();
    await page.close();
    return picture;
}

async function listen(server) {
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    return `http://127.0.0.1:${server.address().port}`;
}

async function main() {
    mkdirSync(out, { recursive: true });
    const { server } = standInServer([], { staticDir: join(root, "dist", "demo") });
    const base = await listen(server);
    const site = await serve(join(root, "dist", "dashboard"));
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        // 1.1: the panel comes out 440 pixels wide, readable when the store halves it.
        const demo = await browser.newPage({
            viewport: { width: 1180, height: 696 },
            deviceScaleFactor: 1.1,
            colorScheme: "dark",
        });
        demo.setDefaultTimeout(WAIT);
        await demo.route(
            (url) => url.hostname !== "127.0.0.1",
            (route) => route.abort(),
        );
        const canvas = await browser.newPage({ deviceScaleFactor: 1 });
        const write = async (file, width, height, html) => {
            await canvas.setViewportSize({ width, height });
            await canvas.setContent(html);
            await canvas.evaluate(() =>
                Promise.all([
                    globalThis.document.fonts.ready,
                    ...[...globalThis.document.images].map((image) => image.decode()),
                ]),
            );
            // The store takes no transparency in pictures: screenshots are opaque already.
            await canvas.screenshot({ path: join(out, file) });
            console.log(`wrote ${file}`);
        };
        const panels = {};
        for (const [file, state, tab, headline, line, without] of SHOTS) {
            await demo.goto(`${base}/index.html?state=${state}&tab=${tab}&frozen=1`);
            const panel = demo.locator("#overlay [data-testid=otc-panel]");
            await panel.waitFor();
            if (without !== "")
                await panel.evaluate((element, selector) => {
                    const sheet = globalThis.document.createElement("style");
                    sheet.textContent = `${selector} { display: none !important; }`;
                    element.append(sheet);
                }, without);
            await demo.waitForTimeout(800);
            panels[tab === "advice" ? state : tab] = png(
                await demo.locator("#overlay").screenshot(),
            );
            await write(
                file,
                1280,
                800,
                shotPage(headline, line, panels[tab === "advice" ? state : tab]),
            );
        }
        const [file, headline, line] = WEEK;
        const address = `http://127.0.0.1:${site.address().port}`;
        await write(file, 1280, 800, shotPage(headline, line, png(await week(browser, address))));
        await write("promo-small.png", 440, 280, smallPage());
        await write("promo-marquee.png", 1400, 560, marqueePage(panels.mine, panels.report));
    } finally {
        await browser.close();
        server.close();
        site.close();
    }
}

const watchdog = setTimeout(() => {
    console.error("store-images: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);
await main();
clearTimeout(watchdog);
