// The Chrome Web Store's pictures (clients/store/): five 1280 x 800 screenshots of the
// panel on the demo's made-up drafts, each beside a line saying what it shows, and the
// two promo tiles. Run it after a change that alters how the panel looks:
//
//     npm run build && npm run store:images
//
// Needs the built demo and Chromium (as for npm run test:e2e; OTC_CHROMIUM names a
// browser binary). Never run in CI: the pictures are checked in. The store wants
// exactly these sizes, so pictures are taken at a device scale of 1.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "../tests/e2e/server.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "store");
const executablePath = process.env.OTC_CHROMIUM;
const WAIT = 20_000;

/** [file, demo state, tab, headline, line under it]. */
export const SHOTS = [
    [
        "screenshot-1-advice.png",
        "mine",
        "advice",
        "Who to take now",
        "The best pick for your team, with the reasons, the moment you're on the clock.",
    ],
    [
        "screenshot-2-who-lasts.png",
        "mine",
        "odds",
        "Who will still be there",
        "Each player's chance to last until your next pick, from how this room drafts.",
    ],
    [
        "screenshot-3-opponents.png",
        "mine",
        "opponents",
        "What the others will do",
        "Who each team is likely to take before you pick again.",
    ],
    [
        "screenshot-4-auction.png",
        "auction",
        "advice",
        "Auctions too",
        "What each player is worth to your team, and when to let a bid go.",
    ],
    [
        "screenshot-5-report.png",
        "report",
        "report",
        "How your draft went",
        "Grades, a power ranking and your season odds when the draft ends.",
    ],
];

const iconData = () =>
    `data:image/png;base64,${readFileSync(join(root, "src/extension/icons/icon-128.png")).toString("base64")}`;

const FONT = `Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;

function shotPage(headline, line, panel) {
    return `<!doctype html><html><head><style>
      html, body { margin: 0; width: 1280px; height: 800px; overflow: hidden; }
      body { background: radial-gradient(circle at 20% 30%, #1d1a12 0%, #0f1318 60%); color: #eef1f5; font-family: ${FONT}; display: flex; align-items: center; }
      .text { width: 620px; padding: 0 0 0 80px; box-sizing: content-box; }
      .brand { display: flex; align-items: center; gap: 12px; font-size: 22px; font-weight: 700; color: #ffb224; margin-bottom: 36px; }
      .brand img { width: 44px; height: 44px; margin: -6px; }
      h1 { font-size: 56px; line-height: 1.08; margin: 0 0 22px; font-weight: 800; letter-spacing: -0.01em; }
      p { font-size: 24px; line-height: 1.4; color: #b6c2cf; margin: 0; }
      .panel { margin-left: auto; margin-right: 60px; border-radius: 18px; box-shadow: 0 24px 80px rgba(0,0,0,.55); display: block; max-height: 740px; }
    </style></head><body>
      <div class="text">
        <div class="brand"><img src="${iconData()}" alt="">Handcuff</div>
        <h1>${headline}</h1>
        <p>${line}</p>
      </div>
      <img class="panel" src="${panel}" alt="">
    </body></html>`;
}

function promoPage(width, height) {
    const big = height > 300;
    return `<!doctype html><html><head><style>
      html, body { margin: 0; width: ${width}px; height: ${height}px; overflow: hidden; }
      body { background: linear-gradient(135deg, #1d1a12 0%, #0f1318 70%); color: #eef1f5; font-family: ${FONT}; display: flex; align-items: center; justify-content: center; gap: ${big ? 48 : 20}px; }
      img { width: ${big ? 220 : 120}px; height: ${big ? 220 : 120}px; }
      h1 { margin: 0; font-size: ${big ? 92 : 44}px; font-weight: 800; letter-spacing: -0.01em; }
      p { margin: ${big ? 12 : 6}px 0 0; font-size: ${big ? 34 : 18}px; color: #ffb224; font-weight: 600; max-width: ${big ? 760 : 240}px; line-height: 1.25; }
    </style></head><body>
      <img src="${iconData()}" alt="">
      <div><h1>Handcuff</h1><p>Fantasy football helper for Sleeper and ESPN</p></div>
    </body></html>`;
}

async function listen(server) {
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    return `http://127.0.0.1:${server.address().port}`;
}

async function main() {
    mkdirSync(out, { recursive: true });
    const { server } = standInServer([], { staticDir: join(root, "dist", "demo") });
    const base = await listen(server);
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const demo = await browser.newPage({
            viewport: { width: 1280, height: 860 },
            deviceScaleFactor: 1,
        });
        demo.setDefaultTimeout(WAIT);
        const canvas = await browser.newPage({ deviceScaleFactor: 1 });
        for (const [file, state, tab, headline, line] of SHOTS) {
            await demo.goto(`${base}/index.html?state=${state}&tab=${tab}&frozen=1`);
            await demo.locator("#overlay [data-testid=otc-panel]").waitFor();
            await demo.waitForTimeout(300);
            const panel = await demo.locator("#overlay").screenshot();
            await canvas.setViewportSize({ width: 1280, height: 800 });
            await canvas.setContent(
                shotPage(headline, line, `data:image/png;base64,${panel.toString("base64")}`),
            );
            await canvas.waitForTimeout(100);
            await canvas.screenshot({ path: join(out, file) });
            console.log(`wrote ${file}`);
        }
        for (const [file, width, height] of [
            ["promo-small.png", 440, 280],
            ["promo-marquee.png", 1400, 560],
        ]) {
            await canvas.setViewportSize({ width, height });
            await canvas.setContent(promoPage(width, height));
            await canvas.waitForTimeout(100);
            await canvas.screenshot({ path: join(out, file) });
            console.log(`wrote ${file}`);
        }
    } finally {
        await browser.close();
        server.close();
    }
}

const watchdog = setTimeout(() => {
    console.error("store-images: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);
await main();
clearTimeout(watchdog);
