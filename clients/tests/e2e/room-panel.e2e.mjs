// The panel beside ESPN's and Sleeper's draft rooms on a small laptop (#1552): it is a strip
// 283 to 400 px wide in a window 633 to 650 px high. On the person's turn the best pick, his
// number and at least one other option are on the first screen, and nothing runs out of the
// strip. Run on the demo page, which feeds the real panel, with the rooms' own styles and the
// packed font added as the extension does.
//
//   npm run build:demo && node tests/e2e/room-panel.e2e.mjs [screenshot-dir]
import { mkdirSync, readFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { createServer as createVite } from "vite";

import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const vite = await createVite({
    root,
    configFile: false,
    logLevel: "error",
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, ws: false },
});
const { ROOM_CSS } = await vite.ssrLoadModule("/src/extension/room.styles.ts");
const { ESPN_DOCK, PANEL_WIDTH, dockPlace } = await vite.ssrLoadModule("/src/extension/dock.ts");
await vite.close();

const server = createServer(async (request, response) => {
    const path = new URL(request.url, "http://x").pathname;
    try {
        const body = await readFile(join(root, "dist/demo", path === "/" ? "index.html" : path));
        response.setHeader("content-type", path.endsWith(".js") ? "text/javascript" : "text/html");
        response.end(body);
    } catch {
        response.statusCode = 404;
        response.end();
    }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));

/** The site's font from its bytes: the demo page has no fonts of its own. */
const faces = [600, 700]
    .map((weight) => {
        const file = join(root, `src/dashboard/public/fonts/barlow-condensed-${weight}-v1.woff2`);
        const bytes = readFileSync(file).toString("base64");
        return `@font-face { font-family: "Barlow Condensed"; font-weight: ${weight}; src: url(data:font/woff2;base64,${bytes}); }`;
    })
    .join("\n");

const ROOMS = [
    { name: "ESPN 1280x633", width: 1280, height: 633, panel: dockPlace(1280, ESPN_DOCK).width },
    // The narrowest strip there is (extension/dock.ts).
    { name: "ESPN 1273x633", width: 1273, height: 633, panel: 280 },
    { name: "ESPN 1366x650", width: 1366, height: 650, panel: dockPlace(1366, ESPN_DOCK).width },
    { name: "Sleeper 1366x650", width: 1366, height: 650, panel: PANEL_WIDTH },
];
/** The same rooms in taller windows, for what only the room's panel folds (#3248). */
const TALLER = [
    { name: "ESPN 1366x768", width: 1366, height: 768, panel: dockPlace(1366, ESPN_DOCK).width },
    { name: "Sleeper 1366x768", width: 1366, height: 768, panel: PANEL_WIDTH },
    { name: "ESPN 1920x1080", width: 1920, height: 1080, panel: dockPlace(1920, ESPN_DOCK).width },
    { name: "Sleeper 1920x1080", width: 1920, height: 1080, panel: PANEL_WIDTH },
];
/** A phone held upright, its browser's bars showing: the panel is the page (less the 4 px
 * `look` leaves round it). */
const PHONE_WIDTHS = [390, 320, 280];
const failed = [];

function check(ok, what) {
    console.log(`${ok ? "ok" : "not ok"}: ${what}`);
    if (!ok) failed.push(what);
}

/** What is whole on the first screen, and what is wider than its place. */
function measure() {
    const panel = document.querySelector(".otc");
    const content = panel.querySelector(".otc-body");
    const body = content.getBoundingClientRect();
    const whole = (element) => {
        const box = element?.getBoundingClientRect();
        return box !== undefined && box.top >= body.top - 1 && box.bottom <= body.bottom + 1;
    };
    const edge = panel.getBoundingClientRect().right;
    // Words cut with "…" are meant to be, and those for a screen reader are 1 px wide.
    const out = [...panel.querySelectorAll("*")].filter((element) => {
        const box = element.getBoundingClientRect();
        // A reason with no room left is kept back for "Why", in a column the list cuts off.
        const list = element.closest(".otc-reasons");
        const back =
            list !== null &&
            globalThis.getComputedStyle(list).overflowX === "hidden" &&
            box.left >= list.getBoundingClientRect().right - 1;
        const aloud = element.closest("thead.otc-sr, [data-open='false'] > .otc-wait-head");
        const seen = !back && aloud === null;
        return seen && box.width > 1 && box.height > 1 && box.right > edge + 1;
    });
    // A name wraps between its words; a word on two lines is one broken in the middle.
    const broken = [...panel.querySelectorAll(".otc-lineup-name")].flatMap((name) => {
        const text = name.firstChild;
        if (text?.nodeType !== 3) return [];
        return [...text.textContent.matchAll(/[^\s-]+/g)]
            .filter((word) => {
                const range = document.createRange();
                range.setStart(text, word.index);
                range.setEnd(text, word.index + word[0].length);
                return range.getClientRects().length > 1;
            })
            .map((word) => word[0]);
    });
    return {
        broken,
        // A word wider than its own place pushes nothing out: ask each tab.
        cut: [...panel.querySelectorAll(".otc-tab")]
            .filter((tab) => tab.scrollWidth > tab.clientWidth)
            .map((tab) => tab.textContent),
        sideways: content.scrollWidth - content.clientWidth,
        name: whole(panel.querySelector(".otc-best-name")),
        // Before the whole-draft answer the band has no number, only the role.
        number: whole(panel.querySelector(".otc-lead-band b, .otc-lead-band .otc-card-role")),
        others: [...panel.querySelectorAll(".otc-table .otc-row")].filter(whole).length,
        plan: [...panel.querySelectorAll(".otc-plan-row")].filter(whole).length,
        rows: [...panel.querySelectorAll(".otc-opp")].map((row) =>
            Math.round(row.getBoundingClientRect().height),
        ),
        bare: [...panel.querySelectorAll(".otc-opp")]
            .filter((row) => row.querySelector(".otc-chip") === null)
            .map((row) => Math.round(row.getBoundingClientRect().height)),
        teams: [...panel.querySelectorAll(".otc-opp")].filter(whole).length,
        head: Math.round(panel.querySelector(".otc-head").getBoundingClientRect().height),
        clock: Math.round(panel.querySelector(".otc-clock").getBoundingClientRect().height),
        out: out.map((element) => element.className || element.tagName).slice(0, 4),
    };
}

/** The toss-up's tiles, "whom you'd get next" and "what waiting costs", as they start. */
function folded() {
    const tops = [...document.querySelectorAll(".otc-level-tile")].map((tile) =>
        Math.round(tile.getBoundingClientRect().top),
    );
    const row = document.querySelector(".otc-wait ul");
    return {
        tiles: tops.length,
        lines: new Set(tops).size,
        says: document.querySelector(".otd-next-says p")?.textContent ?? "",
        table: document.querySelector(".otd-next table") !== null,
        costs: row === null ? null : Math.round(row.getBoundingClientRect().height),
        costsCut: row === null ? 0 : row.scrollWidth - row.clientWidth,
    };
}

/** In Who lasts: the names cut off beside their stars, and the stars out of the panel. */
function starred() {
    const panel = document.querySelector("#overlay").getBoundingClientRect();
    const names = [...document.querySelectorAll(".otc-starred .otc-player-name")];
    const stars = [...document.querySelectorAll(".otc-star")];
    return {
        stars: stars.length,
        cut: names
            .filter((n) => n.scrollHeight > n.clientHeight + 1 || n.scrollWidth > n.clientWidth + 1)
            .map((n) => n.textContent),
        out: stars.filter((star) => star.getBoundingClientRect().right > panel.right).length,
        // A name narrower than this breaks inside its words.
        thin: names.filter((n) => n.getBoundingClientRect().width < 60).length,
    };
}

async function look(browser, room, state, scheme, more = "") {
    const { width, height } = room;
    const page = await browser.newPage({ viewport: { width, height }, colorScheme: scheme });
    try {
        const { port } = server.address();
        await page.goto(`http://127.0.0.1:${port}/index.html?state=${state}&frozen=1${more}`);
        await page.locator(".otc-card, .otc-report-mine, .otc-star, .otc-opps").first().waitFor();
        const place = `#overlay { position: fixed; inset: 4px 4px 4px auto; width: ${room.panel}px !important; }`;
        // After the panel's own sheet, which the demo page draws with the panel.
        await page.evaluate((css) => {
            const style = document.createElement("style");
            style.textContent = css;
            document.body.append(style);
        }, `${faces}\n${ROOM_CSS}\n${place}`);
        await page.evaluate(() => document.fonts.ready);
        await page.waitForTimeout(200);
        const file = `${room.name}-${state}-${scheme}.png`.replaceAll(/[ ]/g, "-");
        if (shots) await page.locator("#overlay").screenshot({ path: join(shots, file) });
        const seen = await page.evaluate(measure);
        if (more.includes("room=1")) return { ...seen, ...(await page.evaluate(folded)) };
        return more.includes("tab=odds") ? { ...seen, ...(await page.evaluate(starred)) } : seen;
    } finally {
        await page.close();
    }
}

const browser = await launchBrowser();
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const room of ROOMS) {
        const clocks = [];
        // Who lasts, with its stars ("My list"): every name whole beside its star.
        const lasts = await look(browser, room, "waiting", "dark", "&tab=odds");
        const where = `${room.name} (${room.panel} px), who lasts`;
        check(lasts.stars > 3, `${where}: ${lasts.stars} stars`);
        check(lasts.cut.length === 0, `${where}: every name is whole beside its star ${lasts.cut}`);
        check(lasts.thin === 0, `${where}: no name is squeezed (${lasts.thin})`);
        check(lasts.out === 0, `${where}: the stars are inside the panel`);
        for (const state of ["mine", "checking", "lost", "waiting"]) {
            const seen = await look(browser, room, state, state === "lost" ? "dark" : "light");
            const what = `${room.name} (${room.panel} px), ${state}`;
            if (state === "waiting")
                check(seen.plan >= 2, `${what}: ${seen.plan} of the plan whole`);
            else {
                check(seen.name && seen.number, `${what}: the best pick and his number show`);
                // The word about a lost connection takes a third of the narrowest panel.
                const least = state === "lost" && room.panel < 300 ? 0 : 1;
                check(seen.others >= least, `${what}: ${seen.others} other options whole`);
            }
            check(seen.out.length === 0, `${what}: nothing runs out of the panel ${seen.out}`);
            check(seen.head <= 60, `${what}: the header is one line (${seen.head} px)`);
            clocks.push(seen.clock);
        }
        // The draft is over: its report stands beside the other tabs.
        for (const scheme of ["light", "dark"]) {
            const seen = await look(browser, room, "report", scheme, "&tab=report");
            const what = `${room.name} (${room.panel} px), report, ${scheme}`;
            check(seen.out.length === 0, `${what}: nothing runs out of the panel ${seen.out}`);
            check(seen.sideways <= 0, `${what}: it doesn't scroll sideways (${seen.sideways} px)`);
            check(seen.cut.length === 0, `${what}: every tab's name fits ${seen.cut}`);
            check(seen.broken.length === 0, `${what}: no name breaks inside a word ${seen.broken}`);
        }
        // Opponents: a short row a team, nothing cut. On the clock, a team that picks before
        // the next turn also has a line of likely players a pick (#2463), twice here.
        const seen = await look(browser, room, "mine", "light", "&tab=opponents");
        const what = `${room.name} (${room.panel} px), opponents`;
        const tallest = Math.max(0, ...seen.rows);
        const bare = Math.max(0, ...seen.bare);
        check(seen.rows.length > 0 && tallest <= 150, `${what}: a row is ${tallest} px at most`);
        check(bare <= 72, `${what}: a row with no likely picks is ${bare} px at most`);
        check(seen.out.length === 0, `${what}: nothing runs out of the panel ${seen.out}`);
        check(seen.sideways <= 0, `${what}: it doesn't scroll sideways (${seen.sideways} px)`);
        check(new Set(clocks).size === 1, `${room.name}: the clock is as tall whoever is up`);
    }
    for (const room of [...ROOMS, ...TALLER]) {
        const where = `${room.name} (${room.panel} px)`;
        const seen = await look(browser, room, "tossup", "dark", "&room=1");
        check(seen.tiles === 3 && seen.lines === 1, `${where}, toss-up: three players in one row`);
        check(seen.says !== "" && !seen.table, `${where}, toss-up: who next, closed: ${seen.says}`);
        // The narrowest strip in the shortest window has his name and number, not all of him.
        const least = room.panel < 300 ? 0 : 1;
        check(seen.others >= least, `${where}, toss-up: ${seen.others} other options whole`);
        check(seen.out.length === 0, `${where}, toss-up: nothing runs out ${seen.out}`);
        const costs = await look(browser, room, "waiting", "light", "&tab=odds&room=1");
        check(
            costs.costs !== null && costs.costs <= 48 && costs.costsCut <= 0,
            `${where}: what waiting costs is one row (${costs.costs} px, ${costs.costsCut} cut)`,
        );
        check(costs.others >= 2, `${where}: ${costs.others} players whole on Who lasts`);
        check(costs.out.length === 0, `${where}: nothing runs out of Who lasts ${costs.out}`);
    }
    for (const width of PHONE_WIDTHS) {
        const phone = { name: `phone ${width}x664`, width, height: 664, panel: width - 8 };
        const seen = await look(browser, phone, "mine", "light", "&tab=opponents");
        check(seen.teams >= 2, `${phone.name}, on the clock: ${seen.teams} teams show whole`);
        check(seen.out.length === 0, `${phone.name}: nothing runs out of the panel ${seen.out}`);
    }
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
if (failed.length > 0) throw new Error(`e2e: ${failed.length} of the checks above failed`);
console.log("e2e: passed");
