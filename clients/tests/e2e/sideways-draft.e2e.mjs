// The live draft and a practice draft on a phone held sideways (#1513), with Safari's bars
// showing (844 x 340, 667 x 331): the best pick and at least three other options are on
// screen at once, on the person's turn and while waiting; the card stays while the options
// scroll; My team and the button that drafts are in the top row; turning the phone keeps the
// tab and the place in it. Upright, what a search finds stands above the phone's keyboard.
// Upright, four teams' likely picks fit the Opponents tab. Runs in WebKit too.
//
//   npm run build:dashboard && node tests/e2e/sideways-draft.e2e.mjs [screenshot-dir]
//
// The demo's made-up draft; nothing reaches the internet.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createServer } from "vite";

import { WAIT, check } from "./audit.mjs";
import { pressCorners } from "./corner-press.mjs";
import { launchBrowser } from "./browser.mjs";
import { practicePlayers, practiceState } from "./league-fixture.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const SIZES = [
    [844, 340],
    [667, 331],
];
const UPRIGHT = { width: 390, height: 664 };
const SEAT = 7;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000);

/** The demo's messages (src/demo/scenario.ts), which are TypeScript: Vite reads them. */
async function demo() {
    const vite = await createServer({
        root,
        configFile: false,
        logLevel: "error",
        optimizeDeps: { noDiscovery: true },
        server: { middlewareMode: true, ws: false },
    });
    const made = await vite.ssrLoadModule("/src/demo/scenario.ts");
    const now = new Date();
    const at = (picksMade) => ({ picksMade, slot: SEAT, lastPickAt: now.toISOString() });
    const auction = made.demoAuctionMessages(at(30));
    const { block } = made.demoAuctionBlock(auction[1], now.getTime());
    const told = { at: now.toISOString(), sentAt: now.toISOString(), nominatingSlot: null };
    const up = {
        platformId: block.playerId,
        playerKey: `sleeper:${block.playerId}`,
        bid: block.bid,
        bidderSlot: block.bidderSlot,
        nominatorSlot: block.nominatorSlot,
        endsAt: new Date(block.endsAt).toISOString(),
    };
    await vite.close();
    return {
        "your turn": made.demoMessages(at(30)),
        waiting: made.demoMessages(at(26)),
        auction: [...auction, { type: "block", ...told, block: up }],
    };
}

const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");

async function newPage(viewport) {
    const context = await browser.newContext({ viewport, hasTouch: true, reducedMotion: "reduce" });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route(/^https:/, (route) => route.fulfill({ status: 404 }));
    return page;
}

/** The live draft as the demo's own team. */
async function live(messages, viewport) {
    const page = await newPage(viewport);
    await page.routeWebSocket(/\/channel$/, (socket) =>
        socket.onMessage((text) => {
            if (!String(text).includes("token")) return;
            for (const message of messages) socket.send(JSON.stringify(message));
        }),
    );
    await page.goto(`${base}/index.html`);
    await page.evaluate(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        ),
    );
    await page.goto(`${base}/index.html?draft=1000000000000000001`);
    await page
        .locator(".otc-picker button")
        .nth(SEAT - 1)
        .click();
    await page.locator(".otc-table .otc-row").first().waitFor();
    return page;
}

async function practice(viewport) {
    const page = await newPage(viewport);
    const clock = { ...practiceState().clock, pickNo: 3, slot: 2, managerId: "m2" };
    const draft = { ...practiceState(), slot: 2, managerId: "m2", picksMade: 2, clock };
    await page.route("**/api/v1/practice/**", (route) => {
        const players = new URL(route.request().url()).pathname.endsWith("/players");
        return route.fulfill({ json: players ? practicePlayers() : { ...draft, yourTurn: true } });
    });
    await page.goto(`${base}/practice/index.html`);
    await page.evaluate(
        (id) => globalThis.localStorage.setItem("ontheclock.practice.v1", id),
        draft.draftId,
    );
    await page.reload();
    await page.locator(".otp-advised button").waitFor();
    await page.locator(".otc-table .otc-row").first().waitFor();
    return page;
}

/** What is on the screen as it stands, nothing scrolled. */
function onScreen() {
    const { innerWidth, innerHeight } = globalThis;
    const box = (selector) => document.querySelector(selector)?.getBoundingClientRect();
    const body = box(".otc-body");
    const whole = (r) =>
        r !== undefined && r.top >= body.top - 1 && r.bottom <= Math.min(body.bottom, innerHeight);
    const card = box(".otc-card-lead, .otc-plan, .otc-block");
    const list = [...document.querySelectorAll(".otc-table .otc-row")];
    const over = (a, b) =>
        a.left < b.right - 1 &&
        b.left < a.right - 1 &&
        a.top < b.bottom - 1 &&
        b.top < a.bottom - 1;
    const bars = [
        ".otc-clock",
        ".otc-foot",
        ".otc-tab:last-child",
        ".otp-advised button",
        ".otp-head-buttons",
    ].filter((selector) => box(selector) !== undefined);
    return {
        name: whole(
            box(
                ".otc-card-lead .otc-best-name, .otc-block .otc-best-name, .otc-plan .otc-player-name",
            ),
        ),
        // Before the whole-draft answer the band has no number, only the role.
        number: whole(
            box(
                ".otc-lead-band b, .otc-lead-band .otc-card-role, .otc-block-verdict b, .otc-plan .otc-chance b",
            ),
        ),
        rows: list.filter((row) => whole(row.getBoundingClientRect())).length,
        beside: list.length > 0 && list[0].getBoundingClientRect().left >= card.right,
        wide: document.documentElement.scrollWidth > innerWidth,
        top: bars
            .filter((selector) => /clock|foot|advised/.test(selector))
            .every((selector) => box(selector).bottom <= 56),
        crossed: bars.flatMap((a, i) =>
            bars
                .slice(i + 1)
                .filter((b) => over(box(a), box(b)))
                .map((b) => `${a} over ${b}`),
        ),
    };
}

async function look(page, what, rows) {
    await page.waitForTimeout(150);
    const seen = await page.evaluate(onScreen);
    if (shots) await page.screenshot({ path: join(shots, `${what.replaceAll(/\W+/g, "-")}.png`) });
    check(seen.name && seen.number, `${what}: the best pick and his number are on screen`);
    check(seen.beside && seen.rows >= rows, `${what}: ${seen.rows} others whole, beside the card`);
    check(seen.top && !seen.wide, `${what}: one row on top, nothing wider than the screen`);
    check(seen.crossed.length === 0, `${what}: nothing over anything else ${seen.crossed}`);
}

/** The options scroll and the card stays where it is. */
async function scrolls(page, what) {
    const moved = await page.evaluate(() => {
        const top = (selector) => document.querySelector(selector).getBoundingClientRect().top;
        const before = [top(".otc-card-lead"), top(".otc-table")];
        document.querySelector(".otc-body").scrollTop = 120;
        return [before[0] - top(".otc-card-lead"), before[1] - top(".otc-table")];
    });
    check(moved[0] === 0 && moved[1] > 50, `${what}: the options scroll by ${moved[1]}, he stays`);
}

/** A search that fits none of the options leaves its box beside the card, under the cursor. */
async function finds(page, what) {
    await page.locator(".otc-body").evaluate((body) => (body.scrollTop = 0));
    await page.getByRole("button", { name: "Find a player" }).click();
    const box = page.locator(".otc-find-input");
    const before = await box.boundingBox();
    await box.fill("zzz");
    await page.locator(".otc-table").waitFor({ state: "detached" });
    const after = await box.boundingBox();
    check(
        after.x === before.x && after.y === before.y,
        `${what}: nobody found, and the search box stays`,
    );
    const clear = await page.getByRole("button", { name: "Clear", exact: true }).boundingBox();
    const all = await page.getByRole("group", { name: /position/i }).boundingBox();
    const apart = clear.x + clear.width <= all.x || clear.y + clear.height <= all.y;
    check(after.width >= 150 && apart, `${what}: the box is ${Math.round(after.width)} px wide`);
}

/** "New draft" asks first, whole on the screen, and "Stay" puts the line back. */
async function asks(page, size) {
    const before = await page.locator(".otp-head").boundingBox();
    await page.getByRole("button", { name: "New draft" }).click();
    const box = await page.getByRole("group", { name: "Leave this draft" }).boundingBox();
    if (shots) await page.screenshot({ path: join(shots, `${size}-leave.png`) });
    const [width, height] = size.split("x").map(Number);
    check(
        box.x >= 0 && box.x + box.width <= width && box.y + box.height <= height,
        `${size}: the question before a new draft is whole on the screen`,
    );
    await page.getByRole("button", { name: "Stay" }).click();
    const after = await page.locator(".otp-head").boundingBox();
    check(after.width === before.width, `${size}: Stay puts the line back`);
}

/** The phone is turned while reading another tab. */
async function turns(messages) {
    const page = await live(messages, UPRIGHT);
    await page.getByRole("tab", { name: "Opponents" }).click();
    const place = () => page.evaluate(() => document.querySelector(".otc-body").scrollTop);
    await page.evaluate(() => (document.querySelector(".otc-body").scrollTop = 150));
    await page.setViewportSize({ width: 844, height: 340 });
    const tab = await page.getByRole("tab", { selected: true }).innerText();
    const turned = await place();
    await page.setViewportSize(UPRIGHT);
    check(
        tab === "Opponents" && turned === 150 && (await place()) === 150,
        `turned and back: still on ${tab}, ${turned} px down`,
    );
    await page.context().close();
}

/** Upright at the person's turn, whom at least four teams will likely take is on the screen,
 * and a team opens, and says who picks for it, by keyboard (#3078). */
async function opponents(messages) {
    const page = await live(messages, { width: 390, height: 844 });
    await page.getByRole("tab", { name: "Opponents" }).click();
    const whole = await page.locator(".otd-opp").evaluateAll((teams) => {
        const end = document.querySelector(".otc-foot").getBoundingClientRect().top;
        const read = (team) =>
            team.querySelector(".op-pic") !== null && team.getBoundingClientRect().bottom <= end;
        return teams.filter(read).length;
    });
    if (shots) await page.screenshot({ path: join(shots, "opponents.png") });
    check(whole >= 4, `upright: whom ${whole} teams will likely take is on the screen`);
    // A press beside a team's name opens the team (#3215).
    const corners = await pressCorners(page, { selector: ".otd-opp-top" });
    check(
        corners.pressed > 0 && corners.missed.length === 0,
        `upright: ${corners.pressed} teams pressed in their corner, missed: ${corners.missed}`,
    );
    const team = page.locator(".otd-opp-top").first();
    await team.focus();
    await page.keyboard.press("Enter");
    const auto = page.locator(".otd-opp").first().getByRole("radio", { name: "Auto", exact: true });
    for (let step = 0; step < 12 && !(await focused(auto)); step += 1)
        await page.keyboard.press("Tab");
    await page.keyboard.press("ArrowRight");
    const next = page.locator(".otd-opp").first().getByRole("radio", { name: "On autopick" });
    check(await focused(next), "upright: Enter opens a team, and the arrows move in its switch");
    await page.context().close();
}

/** On a phone the positions over a list are one row that slides, the last button cut by the
 * screen's edge, and the chosen one stays in sight (#3080). */
async function positions(messages) {
    const page = await live(withKickers(messages), { width: 390, height: 844 });
    await page.getByRole("tab", { name: "Who lasts" }).click();
    const row = page.getByRole("group", { name: "Position" });
    const read = () =>
        row.evaluate((group) => {
            const buttons = [...group.querySelectorAll("button")].map((one) => ({
                name: one.textContent,
                ...one.getBoundingClientRect().toJSON(),
            }));
            return { buttons, wide: document.documentElement.scrollWidth > globalThis.innerWidth };
        });
    if (shots) await page.screenshot({ path: join(shots, "positions.png") });
    const { buttons, wide } = await read();
    const lines = new Set(buttons.map((one) => Math.round(one.top))).size;
    check(
        lines === 1 && !wide && buttons.at(-1).name === "DEF",
        `upright: ${buttons.length} buttons over Who lasts are in ${lines} row`,
    );
    const cut = buttons.find((one) => one.right > 390);
    check(cut === undefined || cut.left < 380, `upright: ${cut?.name} is cut by the edge`);
    await row.getByRole("button", { name: "DEF" }).click();
    await row.evaluate((group) => (group.scrollLeft = 0));
    const chosen = (await read()).buttons.at(-1);
    check(chosen.left >= 0 && chosen.right <= 391, "upright: the chosen button stays in sight");
    await page.context().close();
}

/** The same messages, two of the players in them a kicker and a defense. */
function withKickers(messages) {
    const ids = [...new Set(JSON.stringify(messages.at(-1)).match(/"playerId":"[^"]+"/g))].slice(
        -2,
    );
    const turned = (value) => {
        if (value === null || typeof value !== "object") return;
        const at = ids.indexOf(`"playerId":"${value.playerId}"`);
        if (at >= 0 && "position" in value) value.position = ["K", "DEF"][at];
        Object.values(value).forEach(turned);
    };
    const copy = JSON.parse(JSON.stringify(messages));
    turned(copy);
    return copy;
}

const focused = (one) => one.evaluate((node) => node === document.activeElement);

/** Where an iPhone's keyboard begins on this screen, with the row of suggestions above it. */
const KEYBOARD = 400;

/** Upright, the search and its first match stand over the keyboard, also while a new pick or
 * sale is worked out, and closing the search brings the card back. */
async function searches(messages, name) {
    const page = await live(messages, UPRIGHT);
    const opener = page.getByRole("button", { name: "Find a player" });
    const box = page.locator(".otc-find-input");
    await ((await opener.count()) > 0 ? opener : box).tap();
    await box.fill(await page.locator(".otc-table .otc-player-name").nth(2).innerText());
    await page.locator(".otc-updating").waitFor();
    await page.waitForTimeout(150);
    const seen = await page.evaluate(() => {
        const at = (selector) => document.querySelector(selector).getBoundingClientRect();
        const line = at(".otc-updating");
        const over = [...document.querySelectorAll(".otc-finder button, .otc-find-input")].filter(
            (part) => {
                const r = part.getBoundingClientRect();
                return r.top < line.bottom && line.top < r.bottom;
            },
        );
        return {
            box: at(".otc-find-input").top - at(".otc-body").top,
            match: at(".otc-table .otc-player-name").bottom,
            over: over.length,
            line: line.bottom,
        };
    });
    if (shots) await page.screenshot({ path: join(shots, `search-${name}.png`) });
    // The browser scrolls by whole pixels, so the box can sit half a pixel above the top.
    check(
        seen.box > -1 && seen.box < 20 && seen.match < KEYBOARD,
        `${name}, upright: the search is ${Math.round(seen.box)} px from the top, its first match is ${Math.round(seen.match)} px down`,
    );
    check(
        seen.over === 0 && seen.line < KEYBOARD,
        `${name}, upright: "Updating" covers none of the search`,
    );
    await page.getByRole("button", { name: "Close", exact: true }).tap();
    const card = page.locator(".otc-card-lead, .otc-block").first();
    await page.waitForTimeout(150);
    check(
        (await card.boundingBox()).y >= (await page.locator(".otc-body").boundingBox()).y,
        `${name}, upright: Close goes back to the card`,
    );
    await page.context().close();
}

/** The same draft with a pick or sale in it that the advice is not for yet. */
function behind(messages) {
    const last = messages.findLast((message) => message.snapshot !== undefined);
    return [
        ...messages,
        { ...last, snapshot: { ...last.snapshot, version: last.snapshot.version + 1 } },
    ];
}

const { server } = standInServer(recorded, { staticDir: join(root, "dist/dashboard"), notes: [] });
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
if (shots) mkdirSync(shots, { recursive: true });
try {
    const drafts = await demo();
    for (const [width, height] of SIZES) {
        const size = `${width}x${height}`;
        for (const [name, messages] of Object.entries(drafts)) {
            const page = await live(messages, { width, height });
            // An auction's rows say more, on two lines, under a box that is always there.
            const rows = width < 700 ? 1 : 2;
            await look(page, `${size}, ${name}`, name === "auction" ? rows : 3);
            if (name === "your turn") {
                await scrolls(page, size);
                await finds(page, size);
            }
            await page.context().close();
        }
        const page = await practice({ width, height });
        await look(page, `${size}, practice`, 3);
        await asks(page, size);
        await page.context().close();
    }
    await turns(drafts["your turn"]);
    await opponents(drafts["your turn"]);
    await positions(drafts["your turn"]);
    await searches(behind(drafts["your turn"]), "snake");
    await searches(behind(drafts.auction), "auction");
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
    server.closeAllConnections();
}
