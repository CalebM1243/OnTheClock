// An auction in a living room (issue #2977) with made-up teams and players: a whole
// 10-team auction typed by keyboard, a reload in the middle of a sale, the TV window
// staying in step, at 390, 1440 and 1920 px in dark and light.
// Run after `npm run build:dashboard`: `node tests/e2e/host-auction.e2e.mjs`.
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

const SPOTS_EACH = 8;

async function start(page, teams) {
    await page.getByRole("button", { name: "Auction", exact: true }).click();
    await page.getByRole("textbox", { name: /Teams/ }).fill(teams.join("\n"));
    await page.getByRole("spinbutton", { name: "Players each" }).fill(String(SPOTS_EACH));
    await page.getByRole("spinbutton", { name: "Players each" }).blur();
    await page.getByRole("button", { name: "Start the draft" }).click();
    await page.getByRole("searchbox", { name: "Player" }).waitFor();
}

/** Name, Enter, team, Enter, price, Enter: no mouse. */
async function sell(page, name, team, price, stopAt = "") {
    const box = page.getByRole("searchbox", { name: "Player" });
    await box.fill(name);
    await page
        .getByRole("button", { name: new RegExp(`^${name}`) })
        .first()
        .waitFor();
    await box.press("Enter");
    await page.getByRole("searchbox", { name: "Team that won" }).waitFor();
    if (stopAt === "team") return;
    await page.keyboard.type(String(team + 1));
    await page.keyboard.press("Enter");
    const money = page.getByRole("textbox", { name: /^Price / });
    await money.waitFor();
    if (stopAt === "price") return;
    await page.keyboard.type(String(price));
    await page.keyboard.press("Enter");
    // After the last sale there is nobody left to name.
    if (stopAt !== "last") await box.waitFor();
}

async function audit(page, at, touch, width) {
    const wide = await layoutProblems(page, "#app", width);
    check(wide.length === 0, `${at}: nothing wider than the screen`, wide);
    const small = await targetProblems(page, ".ots-page", touch);
    check(small.length === 0, `${at}: taps are big enough`, small);
    const axe = await axeProblems(page, "#app");
    check(axe.length === 0, `${at}: the accessibility check passes`, axe);
}

const shot = async (page, name) => {
    if (shots) await page.screenshot({ path: join(shots, `${name}.png`) });
};

const held = (page) =>
    page.evaluate(() => JSON.parse(globalThis.localStorage.getItem("ontheclock.host.v1")));

try {
    for (const [width, height, scheme] of [
        [390, 844, "light"],
        [390, 844, "dark"],
        [1440, 900, "light"],
        [1440, 900, "dark"],
    ]) {
        const at = `${width}px ${scheme}`;
        const { context, page, errors, touch } = await open(width, height, scheme, {
            bypassCSP: true,
        });
        await page.goto(url, { waitUntil: "networkidle" });
        await page.getByRole("button", { name: "Auction", exact: true }).click();
        await audit(page, `${at} set-up`, touch, width);
        await shot(page, `set-up-${width}-${scheme}`);
        await start(page, TEAMS.slice(0, 10));
        for (let n = 0; n < 12; n += 1) await sell(page, NAMES[n], n % 10, 5 + n);
        await audit(page, `${at} between sales`, touch, width);
        await shot(page, `running-${width}-${scheme}`);
        await sell(page, NAMES[12], 0, 0, "price");
        await page.keyboard.type("999");
        await page.keyboard.press("Enter");
        await page.getByText(/can pay at most \$\d+ and still fill/).waitFor();
        await audit(page, `${at} a sale refused`, touch, width);
        await shot(page, `on-the-block-${width}-${scheme}`);
        check(errors.length === 0, `${at}: no errors`, errors);
        await context.close();
    }

    // A whole auction, the TV beside it and a reload in the middle of a sale.
    const { context, page, errors } = await open(1440, 900, "dark", { bypassCSP: true });
    await page.goto(url, { waitUntil: "networkidle" });
    await start(page, TEAMS.slice(0, 10));
    const tv = await context.newPage();
    await tv.setViewportSize({ width: 1920, height: 1080 });
    await tv.goto(`${url}?tv`, { waitUntil: "networkidle" });
    let n = 0;
    for (; n < 30; n += 1) await sell(page, NAMES[n], n % 10, 2 + (n % 9));
    await tv.getByText(/Round 3 Dearest/).waitFor({ timeout: 5000 });
    check(true, "the TV sums up a trip round the table");
    await sell(page, NAMES[n], 0, 0, "price");
    await page.reload({ waitUntil: "networkidle" });
    await page.getByRole("textbox", { name: /^Price / }).waitFor();
    check((await held(page)).block.team === 0, "a reload keeps the sale that was on");
    await tv.getByText(NAMES[n], { exact: true }).waitFor();
    check(true, "the TV shows the player on the block");
    await shot(tv, "tv-block-1920");
    await page.getByRole("textbox", { name: /^Price / }).fill("3");
    await page.keyboard.press("Enter");
    for (n += 1; n < 10 * SPOTS_EACH; n += 1)
        await sell(page, NAMES[n], n % 10, 1, n === 10 * SPOTS_EACH - 1 ? "last" : "");
    await page.getByText("The auction is done.").waitFor();
    const sales = (await held(page)).sales;
    check(sales.length === 10 * SPOTS_EACH, "every player is sold", sales.length);
    await tv.getByText("The auction is done", { exact: true }).waitFor();
    // On an upright phone the head wraps: all of it stays on the screen.
    await tv.setViewportSize({ width: 390, height: 844 });
    const head = await tv.evaluate(() => {
        const boxes = [...document.querySelectorAll(".oth-tv-top > *")].map((el) =>
            el.getBoundingClientRect(),
        );
        const inside = boxes.every((b) => b.left >= 0 && b.right <= globalThis.innerWidth);
        const apart = boxes.every((a, i) =>
            boxes.slice(i + 1).every((b) => a.bottom <= b.top + 1 || a.right <= b.left + 1),
        );
        return { inside, apart };
    });
    check(head.inside && head.apart, "the TV's head fits an upright phone", head);
    await tv.setViewportSize({ width: 1920, height: 1080 });
    check(errors.length === 0, "a whole auction: no errors", errors);
    for (const [button, file] of [
        ["Spreadsheet", "auction.csv"],
        ["Picture of the board", "auction-board.png"],
    ]) {
        const [download] = await Promise.all([
            page.waitForEvent("download"),
            page.getByRole("button", { name: button }).click(),
        ]);
        check(download.suggestedFilename() === file, `${button} gives ${file}`);
    }
    await context.close();

    // The TV reads with 8 to 14 teams: every column on the screen, no name of a team cut.
    for (const count of [8, 10, 12, 14]) {
        const t = await open(1920, 1080, "dark", { bypassCSP: true });
        await t.context.addInitScript(
            ([names, players]) => {
                const lineup = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 };
                const sales = Array.from({ length: names.length * 16 }, (_, at) => ({
                    player: {
                        id: String(at + 1),
                        name: players[at % players.length],
                        position: "RB",
                        team: "KC",
                    },
                    team: at % names.length,
                    price: 1 + (at % 9),
                    kept: false,
                    by: at % names.length,
                    wrapped: false,
                }));
                const setup = {
                    teams: names,
                    money: names.map(() => 200),
                    minBid: 1,
                    spots: 16,
                    lineup,
                    seconds: 10,
                };
                globalThis.localStorage.setItem(
                    "ontheclock.host.v1",
                    JSON.stringify({ kind: "auction", setup, sales, turn: 1, block: null }),
                );
            },
            [[...TEAMS, "Extra Point", "Red Flag"].slice(0, count), NAMES],
        );
        for (const [w, h] of [
            [1920, 1080],
            [1280, 720],
        ]) {
            await t.page.setViewportSize({ width: w, height: h });
            await t.page.goto(`${url}?tv`, { waitUntil: "networkidle" });
            await t.page.locator(".oth-tv-auction").waitFor();
            const out = await t.page.evaluate(() => {
                const { document, window } = globalThis;
                return [...document.querySelectorAll(".oth-team")].filter((team) => {
                    const box = team.getBoundingClientRect();
                    return box.bottom > window.innerHeight || box.right > window.innerWidth;
                }).length;
            });
            check(out === 0, `TV ${w}px, ${count} teams: every column on the screen`, out);
            const hidden = await t.page.evaluate(() => {
                const { document } = globalThis;
                return [...document.querySelectorAll(".oth-team")].flatMap((team) => {
                    const foot = team.getBoundingClientRect().bottom;
                    return [...team.querySelectorAll("li")].filter(
                        (player) => player.getBoundingClientRect().bottom > foot + 1,
                    );
                }).length;
            });
            check(hidden === 0, `TV ${w}px, ${count} teams: all 16 players show`, hidden);
            await audit(t.page, `TV ${w}px, ${count} teams`, false, w);
            await shot(t.page, `tv-${count}-${w}`);
        }
        await t.context.close();
    }
} finally {
    await browser.close();
    server.close();
}
process.exit(failed ? 1 : 0);
