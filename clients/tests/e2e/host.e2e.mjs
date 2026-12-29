// Hosting a living room draft (issue #2236) with a made-up league: set up, picks typed by
// keyboard, the TV window following, a reload, no connection, the files, at 320, 390 and
// 1366 px in dark and light, and the TV at 1280 and 1920.
// Run after `npm run build:dashboard`: `node tests/e2e/host.e2e.mjs`.
import { mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { axeProblems, layoutProblems, targetProblems } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { standInServer } from "./server.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const shots = process.env.OTC_SHOTS;
if (shots) mkdirSync(shots, { recursive: true });
let failed = false;
const check = (ok, what, found = "") => {
    console.log(`${ok ? "ok" : "FAIL"}: ${what}${ok ? "" : ` ${JSON.stringify(found)}`}`);
    failed ||= !ok;
};

// Made-up players and teams.
const FIRST = ["Ace", "Bo", "Cal", "Dex", "Eli", "Finn", "Gus", "Hank", "Ike", "Jett"];
const LAST = [
    "Alder",
    "Birch",
    "Cedar",
    "Dunlap",
    "Ember",
    "Frost",
    "Grove",
    "Hale",
    "Ivers",
    "Juniper",
];
const SPOTS = ["RB", "WR", "RB", "WR", "QB", "TE", "WR", "RB", "K", "DEF"];
const CLUBS = ["CHI", "BUF", "KC", "DET", "SF", "PHI", "MIA", "GB"];
const NAMES = LAST.flatMap((last) => FIRST.map((first) => `${first} ${last}`));
const SLEEPER = Object.fromEntries(
    NAMES.map((name, at) => {
        const [first_name, last_name] = name.split(" ");
        const position = SPOTS[(at * 7) % SPOTS.length];
        const team = CLUBS[at % CLUBS.length];
        return [
            String(at + 1),
            { active: true, position, team, first_name, last_name, search_rank: at },
        ];
    }),
);
const TEAMS = [
    "Gravy Boat",
    "Punt Intended",
    "Couch Captains",
    "The Sideliners",
    "Fourth and Nap",
    "Waiver Wire Act",
    "Bench Mobsters",
    "Two Minute Thrill",
    "Snack Formation",
    "Hail Larry",
    "Red Zone Rascals",
    "Kickin' Chickens",
];

const PICTURE =
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><circle cx="32" cy="24" r="14" fill="#789"/><rect x="10" y="42" width="44" height="22" rx="10" fill="#789"/></svg>';

const { server } = standInServer([], { staticDir: join(root, "dist/dashboard"), askSleeper: true });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const url = `http://127.0.0.1:${server.address().port}/host/index.html`;
const browser = await launchBrowser();

async function open(width, height, scheme, more = {}) {
    const touch = width < 700;
    const context = await browser.newContext({
        viewport: { width, height },
        colorScheme: scheme,
        hasTouch: touch,
        isMobile: touch,
        reducedMotion: "reduce",
        deviceScaleFactor: shots ? 2 : 1,
        ...more,
    });
    await context.route("https://api.sleeper.app/v1/players/nfl", (route) =>
        route.fulfill({ json: SLEEPER, headers: { "access-control-allow-origin": "*" } }),
    );
    // Stand-in pictures, so nothing here asks the real picture servers.
    await context.route(/(sleepercdn|espncdn)\.com/, (route) =>
        route.fulfill({ contentType: "image/svg+xml", body: PICTURE }),
    );
    const errors = [];
    context.on("weberror", (error) => errors.push(error.error().message));
    const page = await context.newPage();
    return { context, page, errors, touch };
}

async function start(page) {
    await page.getByRole("textbox", { name: /Teams/ }).fill(TEAMS.join("\n"));
    await page.getByRole("button", { name: "Start the draft" }).click();
    await page.getByRole("searchbox", { name: "Player" }).waitFor();
}

/** Types a whole name and presses Enter. */
async function take(page, name) {
    const box = page.getByRole("searchbox", { name: "Player" });
    await box.fill(name);
    await page
        .getByRole("button", { name: new RegExp(`^${name}`) })
        .first()
        .waitFor();
    await box.press("Enter");
}

async function audit(page, at, touch, width) {
    const wide = await layoutProblems(page, "#app", width);
    check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
    const small = await targetProblems(page, ".ots-page", touch);
    check(small.length === 0, `${at}: taps are big enough`, small);
    const axe = await axeProblems(page, "#app");
    check(axe.length === 0, `${at}: the accessibility check passes`, axe);
}

const shot = async (page, name, more = {}) => {
    if (shots) await page.screenshot({ path: join(shots, `${name}.png`), ...more });
};

try {
    for (const [width, height, scheme] of [
        [320, 640, "dark"],
        [390, 844, "light"],
        [1366, 800, "dark"],
        [1366, 800, "light"],
    ]) {
        const at = `${width}px ${scheme}`;
        const { context, page, errors, touch } = await open(width, height, scheme, {
            bypassCSP: true, // the accessibility checker is put into the page
        });
        await page.goto(url, { waitUntil: "networkidle" });
        await audit(page, `${at} set-up`, touch, width);
        await shot(page, `set-up-${width}-${scheme}`);
        if (width >= 900) {
            const names = await page.locator(".oth-names").boundingBox();
            const rules = await page.locator(".oth-setup .oth-row:visible").first().boundingBox();
            check(rules.x >= names.x + names.width, `${at} set-up: rules stand beside the teams`);
        }
        await start(page);
        for (const name of NAMES.slice(0, 27)) await take(page, name);
        await page.getByRole("searchbox", { name: "Player" }).fill("cedar");
        await audit(page, `${at} drafting`, touch, width);
        await shot(page, `drafting-${width}-${scheme}`);
        await page.getByRole("searchbox", { name: "Player" }).fill("");
        await page.getByRole("button", { name: /^1\.01 / }).click();
        await audit(page, `${at} changing a pick`, touch, width);
        check(errors.length === 0, `${at}: no errors`, errors);
        await context.close();
    }

    // A new pick on the TV: his picture, or his letters where it can't load.
    for (const loads of [true, false]) {
        const at = loads ? "a picture" : "no connection to the pictures";
        const t = await open(1280, 720, "dark", { bypassCSP: true });
        if (!loads) await t.context.route(/(sleepercdn|espncdn)\.com/, (route) => route.abort());
        await t.page.goto(url, { waitUntil: "networkidle" });
        await start(t.page);
        const tv = await t.context.newPage();
        await tv.setViewportSize({ width: 1280, height: 720 });
        await tv.goto(`${url}?tv`, { waitUntil: "networkidle" });
        await take(t.page, NAMES[0]);
        const card = tv.locator(".oth-card");
        await card.locator(loads ? "img.op-head" : "[data-letters]").waitFor({ timeout: 4000 });
        check(true, `the pick card with ${at}`);
        await shot(tv, `tv-card-${loads ? "picture" : "letters"}`);
        await t.context.close();
    }

    // A round finished is summed up after its last card, and a break counts down.
    for (const [w, h] of [
        [1280, 720],
        [1920, 1080],
    ]) {
        const at = `TV ${w}px`;
        const t = await open(1366, 800, "dark", { bypassCSP: true });
        await t.page.goto(url, { waitUntil: "networkidle" });
        await start(t.page);
        const tv = await t.context.newPage();
        await tv.setViewportSize({ width: w, height: h });
        await tv.goto(`${url}?tv`, { waitUntil: "networkidle" });
        for (const name of NAMES.slice(0, 12)) await take(t.page, name);
        const recap = tv.getByRole("region", { name: "Round 1 is done" });
        await recap.waitFor({ timeout: 10_000 });
        const spill = await recap.evaluate((el) => el.scrollHeight - el.clientHeight);
        check(spill <= 0, `${at}: the whole round summary fits`, spill);
        await audit(tv, `${at} round summary`, false, w);
        await shot(tv, `tv-round-${w}`);
        await t.page.getByRole("button", { name: "Break", exact: true }).click();
        await t.page.getByRole("button", { name: "10 minutes" }).click();
        await tv.getByRole("timer", { name: "Break left" }).waitFor();
        check((await recap.count()) === 0, `${at}: the break takes the screen`);
        await audit(tv, `${at} break`, false, w);
        await shot(tv, `tv-break-${w}`);
        await take(t.page, NAMES[12]);
        await tv.getByRole("timer", { name: "Break left" }).waitFor({ state: "detached" });
        check(true, `${at}: a pick ends the break`);
        await t.context.close();
    }

    // Teams on the host's screen, on a phone and a laptop.
    for (const width of [390, 1366]) {
        const at = `${width}px teams`;
        const t = await open(width, 844, "dark", { bypassCSP: true });
        await t.page.goto(url, { waitUntil: "networkidle" });
        await start(t.page);
        for (const name of NAMES.slice(0, 27)) await take(t.page, name);
        await t.page.getByRole("button", { name: "Teams", exact: true }).click();
        await audit(t.page, at, t.touch, width);
        await shot(t.page, `teams-${width}`, { fullPage: true });
        await t.context.close();
    }

    // Every pick in: the TV shows the teams, all on one screen.
    for (const count of [8, 12, 14]) {
        const done = await open(1920, 1080, "dark", { bypassCSP: true });
        await done.context.addInitScript(
            ([names, players]) => {
                const lineup = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 };
                const picks = {};
                players.slice(0, names.length * 15).forEach(([name, position, team], at) => {
                    picks[at + 1] = {
                        player: { id: String(at + 1), name, position, team },
                        kept: false,
                    };
                });
                const setup = { teams: names, rounds: 15, snake: true, lineup, seconds: 0 };
                globalThis.localStorage.setItem(
                    "ontheclock.host.v1",
                    JSON.stringify({ setup, picks, owners: {}, skipped: [], log: [] }),
                );
            },
            [
                [...TEAMS, "Extra Point", "Red Flag"].slice(0, count),
                Array.from({ length: 210 }, (_, at) => [
                    `${NAMES[at % NAMES.length]} ${at}`,
                    SPOTS[(at * 7) % SPOTS.length],
                    CLUBS[at % CLUBS.length],
                ]),
            ],
        );
        await done.page.goto(`${url}?tv`, { waitUntil: "networkidle" });
        for (const [w, h] of [
            [1920, 1080],
            [1280, 720],
        ]) {
            await done.page.setViewportSize({ width: w, height: h });
            const cut = await done.page.evaluate(() => {
                const { document, window } = globalThis;
                const grid = document.querySelector(".oth-teams");
                const teams = [...grid.querySelectorAll(".oth-team")];
                const out = teams.filter((team) => {
                    const box = team.getBoundingClientRect();
                    return box.bottom > window.innerHeight || box.right > window.innerWidth;
                });
                return {
                    teams: teams.length,
                    out: out.length,
                    spill: grid.scrollHeight - grid.clientHeight,
                };
            });
            check(
                cut.teams === count && cut.out === 0 && cut.spill <= 0,
                `TV ${w}px, ${count} teams done: every team on the screen`,
                cut,
            );
            await audit(done.page, `TV ${w}px, ${count} teams done`, false, w);
            await shot(done.page, `tv-done-${count}-${w}`);
        }
        await done.context.close();
    }

    // Straight from the draw: the names are there in the drawn order.
    for (const width of [320, 1366]) {
        const at = `${width}px from the draw`;
        const drawn = await open(width, 800, "dark", { bypassCSP: true });
        await drawn.context.addInitScript((names) => {
            const draw = { names, balls: null, at: Date.now(), count: 1, shown: names.length };
            globalThis.localStorage.setItem(
                "ontheclock.draft-order.v1",
                JSON.stringify({ teams: [], drawn: draw }),
            );
        }, TEAMS);
        await drawn.page.goto(url, { waitUntil: "networkidle" });
        const names = await drawn.page.getByRole("textbox", { name: /Teams/ }).inputValue();
        check(names === TEAMS.join("\n"), `${at}: the names are in order`, names);
        await drawn.page.getByText(/^In the order you drew at /).waitFor();
        await audit(drawn.page, at, drawn.touch, width);
        await shot(drawn.page, `drawn-${width}`);
        await drawn.context.close();
    }

    // The server's own content policy, two windows, a reload and no connection.
    const { context, page, errors } = await open(1366, 800, "dark", { acceptDownloads: true });
    await page.goto(url, { waitUntil: "networkidle" });
    await start(page);
    const [tv] = await Promise.all([
        context.waitForEvent("page"),
        page.getByRole("button", { name: "Open the TV window" }).click(),
    ]);
    await tv.setViewportSize({ width: 1920, height: 1080 });
    await tv.waitForLoadState("networkidle");
    for (const name of NAMES.slice(0, 40)) await take(page, name);
    await tv.getByText(NAMES[39], { exact: true }).waitFor({ timeout: 5000 });
    check(true, "the TV holds up the new pick");
    await shot(tv, "tv-new-pick-1920");
    await tv.getByText(NAMES[39], { exact: true }).waitFor({ state: "detached", timeout: 10_000 });
    check((await tv.locator(".oth-board td[data-pos]").count()) === 40, "the TV has all 40 picks");
    await shot(tv, "tv-board-1920");
    const wide = await layoutProblems(tv, "#app", 1920);
    check(wide.length === 0, "TV 1920: nothing wider than the screen", wide);
    await tv.setViewportSize({ width: 1280, height: 720 });
    await shot(tv, "tv-board-1280");
    check((await tv.getByRole("searchbox").count()) === 0, "nothing to type into on the TV");
    await tv.close();
    await take(page, NAMES[40]);
    const again = await context.newPage();
    await again.goto(`${url}?tv`, { waitUntil: "networkidle" });
    check(
        (await again.locator(".oth-board td[data-pos]").count()) === 41,
        "a TV opened again has every pick",
    );
    await again.close();

    await page.reload({ waitUntil: "networkidle" });
    check(
        (await page.locator(".oth-board td[data-pos]").count()) === 41,
        "a reload keeps the draft",
    );
    await context.setOffline(true);
    await take(page, NAMES[41]);
    await page.getByRole("button", { name: "Undo" }).click();
    await take(page, NAMES[42]);
    check(
        (await page.locator(".oth-board td[data-pos]").count()) === 42,
        "picks go on with no connection",
    );
    for (const [button, file] of [
        ["Save a file", "draft.json"],
        ["Spreadsheet", "draft.csv"],
        ["Picture of the board", "draft-board.png"],
    ]) {
        const [download] = await Promise.all([
            page.waitForEvent("download"),
            page.getByRole("button", { name: button }).click(),
        ]);
        check(download.suggestedFilename() === file, `${button} gives ${file}`);
        if (shots && file.endsWith("png")) await download.saveAs(join(shots, file));
    }
    await page.emulateMedia({ media: "print" });
    check(
        (await page.locator(".oth-lists").isVisible()) &&
            !(await page.locator(".oth-run").isVisible()),
        "printing gives the team lists alone",
    );
    await shot(page, "print-team-lists");
    check(errors.length === 0, "two windows: no errors", errors);
    await context.close();
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
