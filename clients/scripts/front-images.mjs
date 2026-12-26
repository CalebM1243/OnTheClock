// The front page's two pictures, made from the demo's invented draft: the panel on a
// phone (src/dashboard/public/front-panel.jpg) and the share picture a link shows in a
// chat (src/dashboard/public/share.png, 1200 x 630). Run it after the panel's look changes:
//
//     npm run build:demo && npm run build:dashboard && npm run front:images
//
// While the front page has a clip (front-draft.mp4), front-panel.jpg is that clip's first
// frame: a new panel picture would jump when the clip starts, so this leaves it alone
// and draws the share picture from it.
//
// Needs Chromium (OTC_CHROMIUM names a binary). Never run in CI: the pictures are checked in.
// The share picture is our own drawing: the mark, words and the panel, no league, no player photos.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, serve } from "../tests/e2e/audit.mjs";
import { answerAll, json, remember } from "../tests/e2e/league-answers.mjs";
import { lineupAdvice } from "../tests/e2e/league-fixture.mjs";
import { standInServer } from "../tests/e2e/server.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "src/dashboard/public");
const executablePath = process.env.OTC_CHROMIUM;
const WAIT = 20_000;
/** The panel without its header (name and logo), down to the second option: 390 x 664. */
export const PANEL_CLIP = { x: 0, y: 48, width: 390, height: 664 };

/** Whether front-panel.jpg in this folder is the clip's first frame, so not ours to redraw. */
export function clipOwnsPanel(folder) {
    return existsSync(join(folder, "front-draft.mp4"));
}

const FONT = `Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;

const MARK = readFileSync(join(out, "handcuff-mark.svg"), "utf8");

/** The app's headline font, as on the front page and beside every logo. */
const HEAD = readFileSync(join(root, "src/dashboard/public/fonts/barlow-condensed-700-v1.woff2"));

export function sharePage(panel) {
    return `<!doctype html><html><head><style>
      @font-face { font-family: Head; font-weight: 700; src: url(data:font/woff2;base64,${HEAD.toString("base64")}) format("woff2"); }
      html, body { margin: 0; width: 1200px; height: 630px; overflow: hidden; }
      body { background: radial-gradient(circle at 15% 25%, #33240f 0%, #1a1210 62%); color: #f6f1e6; font-family: ${FONT}; display: flex; align-items: center; }
      .text { width: 640px; padding-left: 72px; box-sizing: border-box; }
      .brand { display: flex; align-items: center; gap: 14px; font-family: Head; font-size: 64px; line-height: 1; font-weight: 700; margin-bottom: 28px; }
      .brand svg { width: 48px; height: 48px; }
      h1 { font-family: Head; font-size: 80px; line-height: 1.02; margin: 0 0 24px; font-weight: 700; }
      p { font-size: 26px; line-height: 1.4; color: #d6c7b6; margin: 0; }
      .panel { margin-left: auto; margin-right: 72px; height: 520px; border-radius: 18px; box-shadow: 0 24px 80px rgba(0,0,0,.55); }
    </style></head><body>
      <div class="text">
        <div class="brand">${MARK}Handcuff</div>
        <h1>Built to help you win your league.</h1>
        <p>Live draft help is the specialty. Then your lineup, waivers and trades, all season.</p>
      </div>
      <img class="panel" src="${panel}" alt="">
    </body></html>`;
}

/** Made-up players for the lineup picture (the test league's own are "Player 1" and so on):
 * invented names, a club each, initials on the discs and no photos. */
const LINEUP_NAMES = [
    ["Jordan Reyes", "QB", "BUF"],
    ["Marcus Tolliver", "RB", "SF"],
    ["Devon Calloway", "RB", "DAL"],
    ["Eli Branson", "WR", "MIN"],
    ["Tyree Haskins", "WR", "CIN"],
    ["Cole Whitaker", "TE", "KC"],
    ["Amari Boyd", "WR", "MIA"],
    ["Nate Kessler", "K", "BAL"],
];
const SHOW_WIDTH = 390;

/** The three pictures under the front page's first screen: the week card, the best lineup
 * and the playoff chances, drawn by the League pages themselves on the test league, in the dark
 * look and the light one (front-week-dark.jpg and so on). */
async function leaguePictures(browser) {
    const server = await serve(join(root, "dist", "dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    try {
        for (const scheme of ["dark", "light"]) {
            const page = await browser.newPage({
                ...PHONE,
                viewport: { width: SHOW_WIDTH, height: 844 },
                deviceScaleFactor: 2,
                colorScheme: scheme,
            });
            page.setDefaultTimeout(WAIT);
            await answerAll(page, false);
            await page.route(/\/lineup(\?|$)/, (route) => {
                const advice = lineupAdvice();
                advice.projectionsAt = new Date(Date.now() - 3_600_000).toISOString();
                // A week the team is ahead in, so the card shows what it does when it matters.
                Object.assign(advice, {
                    pointsSet: 118.7,
                    pointsBest: 126.3,
                    opponentPoints: 111.4,
                    oddsSet: 0.64,
                    oddsBest: 0.78,
                    oddsIfTheyFix: 0.7,
                });
                delete advice.playoffs; // a week like any other
                advice.best = advice.best.map((row, i) =>
                    row.player === null
                        ? row
                        : {
                              ...row,
                              player: {
                                  ...row.player,
                                  playerId: LINEUP_NAMES[i][0],
                                  name: LINEUP_NAMES[i][0],
                                  position: LINEUP_NAMES[i][1],
                                  team: LINEUP_NAMES[i][2],
                              },
                          },
                );
                return json(route, advice);
            });
            await page.goto(`${base}/league/`);
            await remember(page);
            await page.locator(".otl-match").first().waitFor();
            await page.waitForTimeout(600);
            await page
                .locator(".otl-match")
                .first()
                .screenshot({
                    path: join(out, `front-week-${scheme}.jpg`),
                    type: "jpeg",
                    quality: 84,
                });
            // Five rows, cut on a row's edge.
            await page.getByRole("button", { name: "Lineup", exact: true }).click();
            await page.locator(".otl-best tbody tr").first().waitFor();
            await page.waitForTimeout(400);
            const best = await page.locator(".otl-best").first().boundingBox();
            const rows = page.locator(".otl-best tbody tr");
            const fifth = await rows.nth(4).boundingBox();
            await page.screenshot({
                path: join(out, `front-lineup-${scheme}.jpg`),
                type: "jpeg",
                quality: 84,
                fullPage: true,
                clip: {
                    x: best.x,
                    y: best.y,
                    width: best.width,
                    height: fifth.y + fifth.height - best.y + 2,
                },
            });
            await page
                .getByRole("group", { name: "Section" })
                .getByRole("button", { name: "More", exact: true })
                .click();
            await page.getByRole("button", { name: "Playoff odds", exact: true }).click();
            const card = page.locator(".otl-leadcard").first();
            await card.waitFor();
            // A picture of a button would only be pressed for nothing.
            await card.getByRole("button").evaluateAll((all) => all.forEach((b) => b.remove()));
            await page.waitForTimeout(600);
            await card.screenshot({
                path: join(out, `front-chances-${scheme}.jpg`),
                type: "jpeg",
                quality: 84,
            });
            await page.close();
        }
        console.log("wrote front-week, front-lineup and front-chances, dark and light");
    } finally {
        server.close();
    }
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
            viewport: { width: 390, height: 844 },
            deviceScaleFactor: 2,
            // Dark: it reads as a phone on the dark page and on the light one.
            colorScheme: "dark",
        });
        demo.setDefaultTimeout(WAIT);
        await demo.goto(`${base}/index.html?state=mine&tab=advice&frozen=1`);
        await demo.locator("#overlay [data-testid=otc-panel]").waitFor();
        await demo.waitForTimeout(300);
        let panel = await demo.screenshot({ clip: PANEL_CLIP, type: "jpeg", quality: 84 });
        if (clipOwnsPanel(out)) {
            // The share picture shows the same card the page's picture (the clip's first frame) does.
            panel = readFileSync(join(out, "front-panel.jpg"));
            console.log("kept front-panel.jpg: it is the first frame of front-draft.mp4");
        } else {
            writeFileSync(join(out, "front-panel.jpg"), panel);
            console.log("wrote front-panel.jpg");
        }
        const canvas = await browser.newPage({
            viewport: { width: 1200, height: 630 },
            deviceScaleFactor: 1,
        });
        await canvas.setContent(sharePage(`data:image/jpeg;base64,${panel.toString("base64")}`));
        await canvas.waitForTimeout(100);
        await canvas.screenshot({ path: join(out, "share.png") });
        console.log("wrote share.png");
        await leaguePictures(browser);
    } finally {
        await browser.close();
        server.close();
    }
}

if (import.meta.url === `file://${process.argv[1]}`) {
    const watchdog = setTimeout(() => {
        console.error("front-images: still running after three minutes, giving up");
        process.exit(2);
    }, 180_000);
    await main();
    clearTimeout(watchdog);
}
