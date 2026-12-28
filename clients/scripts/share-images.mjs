// The picture a link to each page shows in a chat (src/dashboard/public/share-<page>.png,
// 1200 x 630): the mark, the page's name big, one sentence and a cut of the page itself,
// drawn from made-up answers. A page names its picture in its page.json (`sharePicture`).
// Run it after one of these pages changes its look:
//
//     npm run build:dashboard && npm run share:images
//
// The pictures carry no result and no number (docs/CLAIMS.md): each cut leaves those out.
// Needs Chromium (OTC_CHROMIUM names a binary). Never run in CI: the pictures are checked in.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, serve } from "../tests/e2e/audit.mjs";
import { answerAll, json, remember } from "../tests/e2e/league-answers.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const out = join(root, "src/dashboard/public");
const executablePath = process.env.OTC_CHROMIUM;
const WAIT = 20_000;
const CODES =
    "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split(
        " ",
    );
const FIRSTS = ["Jordan", "Marcus", "Devon", "Eli", "Tyree", "Cole", "Amari", "Nate"];
const LASTS = ["Reyes", "Tolliver", "Calloway", "Branson", "Haskins", "Whitaker", "Boyd"];
const invented = (n) => `${FIRSTS[n % FIRSTS.length]} ${LASTS[(n * 3) % LASTS.length]}`;

const HANDCUFFS = {
    line: "Depth charts as of today.",
    teams: CODES.map((team, i) => ({
        team,
        name: `${team} backfield`,
        logo: team.toLowerCase(),
        starter: invented(i),
        backup: invented(i + 17),
    })),
};

const SCHEDULE = {
    season: 2026,
    week: 9,
    clubs: CODES.map((team, i) => ({
        team,
        weeks: Array.from({ length: 18 }, (_, week) => {
            const other = CODES[(i + week + 1) % CODES.length];
            const home = (week + i) % 2 === 0;
            return (week + i) % 9 === 8 ? null : { opponent: other, home, neutral: false };
        }),
    })),
};

/** Hides every part of the page that states a result or a number. */
const NO_FIGURES = `.otg-answer, .otg-group h3, .otg-effects, .otg-bars, .otg-seasons, .otg-verdict { display: none !important; }`;

/** Each page's picture: its folder, the words on the left, and the part of the page shown:
 * from `top` (a selector) down `height` pixels at most. */
export const PICTURES = [
    {
        page: "team-names",
        title: "Fantasy team names",
        sentence: "From your own players, any player or a theme. Tap one to copy it.",
        top: ".ots-page",
        height: 520,
    },
    {
        page: "host",
        title: "Host a draft",
        sentence: "Type the picks in and show the draft board on your TV.",
        top: ".ots-page",
        height: 520,
    },
    {
        page: "draft-order",
        title: "Draft order",
        sentence: "Draw your league's draft order in front of everyone.",
        top: ".ots-page",
        height: 520,
    },
    {
        page: "guillotine",
        title: "Guillotine calculator",
        sentence: "Your chance of scoring lowest this week, from a few projections.",
        top: ".ots-page",
        height: 170,
    },
    {
        page: "handcuffs",
        title: "Handcuffs",
        sentence: "Should you hold your running back's backup? Every team's, listed.",
        top: ".oth-list",
        height: 520,
    },
    {
        page: "strategies",
        title: "Draft strategies",
        sentence: "Zero RB, Hero RB and more, tested on real drafts.",
        top: ".otg-rows",
        height: 420,
        whole: true,
        style: NO_FIGURES,
    },
    {
        page: "grade",
        title: "Grade your draft",
        sentence: "Paste a finished Sleeper draft's link and see every team's grade.",
        top: ".otgr-ask",
        height: 250,
    },
    {
        page: "schedule",
        title: "NFL schedule",
        sentence: "Every club's opponents and byes, week by week.",
        top: ".ons-year",
        whole: true,
        height: 520,
    },
];

const HEAD = readFileSync(join(out, "fonts/barlow-condensed-700-v1.woff2")).toString("base64");
const MARK = readFileSync(join(out, "handcuff-mark.svg"), "utf8");

export function sharePage({ title, sentence }, shot) {
    return `<!doctype html><html><head><style>
      @font-face { font-family: Head; font-weight: 700; src: url(data:font/woff2;base64,${HEAD}) format("woff2"); }
      html, body { margin: 0; width: 1200px; height: 630px; overflow: hidden; }
      body { background: radial-gradient(circle at 15% 25%, #33240f 0%, #1a1210 62%); color: #f6f1e6; font-family: Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; display: flex; align-items: center; }
      .text { width: 640px; padding-left: 72px; box-sizing: border-box; }
      .brand { display: flex; align-items: center; gap: 14px; font-family: Head; font-size: 48px; line-height: 1; font-weight: 700; margin-bottom: 36px; }
      .brand svg { width: 38px; height: 38px; }
      h1 { font-family: Head; font-size: 96px; line-height: 1; margin: 0 0 24px; font-weight: 700; text-wrap: balance; }
      p { font-size: 28px; line-height: 1.4; color: #d6c7b6; margin: 0; }
      .cut { margin-left: auto; margin-right: 72px; width: 390px; border-radius: 18px; box-shadow: 0 24px 80px rgba(0,0,0,.55); }
    </style></head><body>
      <div class="text">
        <div class="brand">${MARK}Handcuff</div>
        <h1>${title}</h1>
        <p>${sentence}</p>
      </div>
      <img class="cut" src="data:image/jpeg;base64,${shot.toString("base64")}" alt="">
    </body></html>`;
}

/** The part of the page a picture shows, as a JPEG. */
async function cut(browser, base, picture) {
    const page = await browser.newPage({ ...PHONE, deviceScaleFactor: 2, colorScheme: "dark" });
    page.setDefaultTimeout(WAIT);
    await answerAll(page, false);
    await page.route("**/api/v1/handcuffs", (route) => json(route, HANDCUFFS));
    await page.route("**/api/v1/nfl/schedule", (route) => json(route, SCHEDULE));
    await page.goto(`${base}/${picture.page}/`);
    if (picture.page === "schedule") {
        await remember(page);
        await page.reload();
    }
    await page.waitForLoadState("networkidle");
    // The bar at the foot of a phone would lie across the cut.
    await page.addStyleTag({
        content: `.ot-bar { display: none !important; }${picture.style ?? ""}`,
    });
    await page.waitForTimeout(500);
    const what = page.locator(picture.top).first();
    await what.scrollIntoViewIfNeeded();
    const box = await what.boundingBox();
    const scroll = await page.evaluate(() => globalThis.scrollY);
    const shot = await page.screenshot({
        type: "jpeg",
        quality: 90,
        fullPage: true,
        clip: {
            x: 0,
            y: box.y + scroll - 8,
            width: 390,
            // A heading is only where the cut starts: what follows it is shown too.
            height: picture.whole ? picture.height : Math.min(box.height + 16, picture.height),
        },
    });
    await page.close();
    return shot;
}

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const canvas = await browser.newPage({ viewport: { width: 1200, height: 630 } });
        for (const picture of PICTURES) {
            await canvas.setContent(sharePage(picture, await cut(browser, base, picture)));
            await canvas.waitForTimeout(100);
            await canvas.screenshot({ path: join(out, `share-${picture.page}.png`) });
            console.log(`wrote share-${picture.page}.png`);
        }
    } finally {
        await browser.close();
        server.close();
    }
}

if (import.meta.url === `file://${process.argv[1]}`) {
    const watchdog = setTimeout(() => {
        console.error("share-images: still running after three minutes, giving up");
        process.exit(2);
    }, 180_000);
    await main();
    clearTimeout(watchdog);
}
