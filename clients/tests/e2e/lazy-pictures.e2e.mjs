// Pictures a person can't see yet are not fetched, in a real browser: a long list of players
// asks the picture server only for the faces near the screen, and the front page asks only
// for the pictures of the look in use (light or dark), the ones far down not before a scroll.
// A picture's address is its last attribute for this (`src` after `loading="lazy"`): set
// first, the page that takes over from its drawn first screen fetched all of them at once.
//
//   npm run build:dashboard && node tests/e2e/lazy-pictures.e2e.mjs
//
// Nothing here reaches the internet: every request the pages make is answered here.
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { DESKTOP, PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dist = process.env.OTC_DASHBOARD ?? join(root, "dist/dashboard");

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-lazy-pictures-"));
symlinkSync(dist, join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const PLAYERS = 260;
const boardPlayer = (n) => ({
    playerId: `${n}`,
    name: `Player Number${n}`,
    position: ["QB", "RB", "WR", "TE"][n % 4],
    team: "KC",
    points: 400 - n,
    value: 300 - n,
    valueRank: n,
    overallTier: Math.ceil(n / 10),
    positionTier: Math.ceil(n / 40),
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
});
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: Array.from({ length: PLAYERS }, (_, i) => boardPlayer(i + 1)),
};
const json = (body, status = 200) => ({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
});
/** One grey dot: what the picture server answers here. */
const DOT = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64",
);

/** Down the page in steps, each drawn before the next: a browser notices what is near the
 * screen when it draws, and on a busy machine a timed run could pass pictures by (#3330). */
const toFoot = (page) =>
    page.evaluate(async () => {
        const page = globalThis.document.documentElement;
        for (let y = 0; y <= page.scrollHeight; y += 500) {
            globalThis.scrollTo(0, y);
            await new Promise((resolve) => {
                // A page that has stopped drawing must not hang the check.
                setTimeout(resolve, 1000);
                globalThis.requestAnimationFrame(() => globalThis.requestAnimationFrame(resolve));
            });
        }
    });

/** Each of the front page's six pictures brought into view in turn and loaded there. */
async function lookAtPictures(page, scheme) {
    const pictures = page.locator(".otf-show-picture img").filter({ visible: true });
    const count = await pictures.count();
    check(count === 6, `${scheme} look: the page shows six pictures (${count})`);
    for (const picture of await pictures.elementHandles()) {
        await picture.evaluate((img) => img.scrollIntoView({ block: "center" }));
        try {
            await page.waitForFunction((img) => img.complete, picture);
        } catch (error) {
            const name = await picture.getAttribute("src");
            throw new Error(`${scheme} look: ${name} did not load once in view`, { cause: error });
        }
    }
}

/** The Prep board's long list: faces near the screen only, the rest as they are scrolled to. */
async function longList(browser, base, settings, name) {
    const context = await browser.newContext(settings);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const faces = new Set();
    await page.route(/sleepercdn|espncdn/, (route) => {
        faces.add(route.request().url());
        return route.fulfill({ status: 200, contentType: "image/png", body: DOT });
    });
    await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
    await page.route("**/api/v1/board/notes", (route) => route.fulfill(json([])));
    await page.route("**/api/v1/board?**", (route) => route.fulfill(json(BOARD)));
    await page.addInitScript(() => {
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
    });
    try {
        await page.goto(`${base}/app/board/`);
        await page.waitForFunction(
            (all) => globalThis.document.querySelectorAll(".otb-row").length === all,
            PLAYERS,
        );
        await page.waitForTimeout(1000);
        const before = faces.size;
        check(before > 0, `${name}: the faces on the screen are fetched (${before})`);
        check(
            before <= PLAYERS / 3,
            `${name}: of ${PLAYERS} players' faces, those far off the screen wait (${before} fetched)`,
        );
        await toFoot(page);
        await page.waitForFunction((n) => n < globalThis.document.images.length, before);
        await page.waitForTimeout(500);
        check(
            faces.size > before,
            `${name}: scrolling down fetches the faces that come into view (${faces.size})`,
        );
    } finally {
        await context.close();
    }
}

/** The front page as a stranger opens it, in the look the device asks for. */
async function frontPage(browser, base, scheme) {
    const other = scheme === "dark" ? "light" : "dark";
    const context = await browser.newContext({ ...PHONE, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const asked = [];
    page.on("request", (request) => {
        const shot = /front-[a-z]+-(?:light|dark)\.jpg/.exec(request.url());
        if (shot !== null) asked.push(shot[0]);
    });
    await page.route("**/auth/me", (route) => route.fulfill(json({ detail: "no" }, 401)));
    await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
    // How far ahead a browser fetches is its own affair (1250 to 2500 px, by the line it
    // thinks it is on), and the real page is about that long: the last picture is put far
    // past any of it, so that whether it waits doesn't hang on the browser's guess.
    // In the page as it arrives, so it holds before anything is drawn: added by a script
    // afterwards, a browser may already have looked at the drawn first screen's pictures.
    await page.route(`${base}/app/`, async (route) => {
        const answer = await route.fetch();
        const body = (await answer.text()).replace(
            "</head>",
            '<style>li:has(img[src*="front-player"]) { margin-top: 8000px; }</style></head>',
        );
        await route.fulfill({ response: answer, body });
    });
    try {
        await page.goto(`${base}/app/`);
        await page.getByRole("heading", { level: 1 }).waitFor();
        // The app has taken over from the drawn first screen: that is when all were fetched.
        await page.locator("#app:not(:has([data-boot]))").waitFor();
        await page.waitForTimeout(1500);
        const early = [...new Set(asked)];
        check(
            early.every((name) => name.endsWith(`-${scheme}.jpg`)),
            `${scheme} look: no picture of the ${other} look is fetched (${early})`,
        );
        check(
            !early.includes(`front-player-${scheme}.jpg`),
            `${scheme} look: a picture far down the page waits for a scroll (fetched: ${early})`,
        );
        await lookAtPictures(page, scheme);
        const all = [...new Set(asked)];
        check(
            all.length === 6 && all.every((name) => name.endsWith(`-${scheme}.jpg`)),
            `${scheme} look: each brought into view, the six ${scheme} pictures are in and no other (${all})`,
        );
    } finally {
        await context.close();
    }
}

async function main() {
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    try {
        await longList(browser, base, PHONE, "phone");
        await longList(browser, base, DESKTOP, "desktop");
        await frontPage(browser, base, "light");
        await frontPage(browser, base, "dark");
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    console.log("e2e: passed");
}

await main();
