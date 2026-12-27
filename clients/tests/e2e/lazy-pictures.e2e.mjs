// Pictures that may wait do: the front page asks only for the pictures of the look it is
// shown in, and a long list asks for the faces near the top, not for all of them. Both
// depend on each <img> being told to wait before it is given its address.
//
//   npm run build:dashboard && node tests/e2e/lazy-pictures.e2e.mjs
import { mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const PLAYERS = 260;
const player = (n) => ({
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
    players: Array.from({ length: PLAYERS }, (_, i) => player(i + 1)),
};
const ONE_PIXEL = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
    "base64",
);

/** Waits until `list` has not grown for half a second. */
async function settled(page, list) {
    const end = Date.now() + WAIT;
    let seen = -1;
    while (seen !== list.length) {
        if (Date.now() > end) throw new Error("e2e: the pictures never stopped coming");
        seen = list.length;
        await page.waitForTimeout(500);
    }
}

async function frontPage(browser, look) {
    const me = { signedIn: false, google: true, signup: "invite" };
    const { server } = standInServer([], { staticDir: dashboard, me, askSleeper: true });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const context = await browser.newContext({ ...PHONE, colorScheme: look });
    const page = await context.newPage();
    const pictures = [];
    page.on("request", (request) => {
        const found = /front-\w+-(dark|light)\.jpg/.exec(request.url());
        if (found) pictures.push(found[0]);
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.getByRole("heading", { level: 1 }).waitFor();
    // Down the whole page, so that every picture shown in this look has its turn.
    for (let y = 0; y < 8000; y += 400) await page.mouse.wheel(0, 400);
    await page.evaluate(() => globalThis.scrollTo(0, document.scrollingElement.scrollHeight));
    await settled(page, pictures);
    const other = look === "dark" ? "light" : "dark";
    check(
        pictures.some((name) => name.endsWith(`-${look}.jpg`)) &&
            !pictures.some((name) => name.endsWith(`-${other}.jpg`)),
        `the ${look} front page asks only for its own pictures (${pictures.join(" ")})`,
    );
    await context.close();
    server.close();
}

async function longList(browser) {
    const site = mkdtempSync(join(tmpdir(), "otc-lazy-"));
    symlinkSync(dashboard, join(site, "app"));
    writeFileSync(join(site, "index.html"), "");
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const context = await browser.newContext(PHONE);
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const json = (body) => ({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(body),
    });
    const faces = [];
    await page.route(/sleepercdn|espncdn/, (route) => {
        faces.push(route.request().url());
        return route.fulfill({ contentType: "image/png", body: ONE_PIXEL });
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
    await page.goto(`${base}/app/board/`);
    await page.waitForFunction((n) => document.querySelectorAll(".otb-row").length >= n, PLAYERS);
    await settled(page, faces);
    const before = faces.length;
    check(
        before > 0 && before < PLAYERS / 2,
        `a list of ${PLAYERS} asks for ${before} faces before a scroll`,
    );
    await page.evaluate(() => globalThis.scrollTo(0, document.scrollingElement.scrollHeight));
    await page.waitForTimeout(500);
    await settled(page, faces);
    check(faces.length > before, `and for more once scrolled (${faces.length})`);
    await context.close();
    server.close();
}

const browser = await launchBrowser();
try {
    await frontPage(browser, "dark");
    await frontPage(browser, "light");
    await longList(browser);
    console.log("e2e: passed");
} finally {
    await browser.close();
    clearTimeout(watchdog);
}
