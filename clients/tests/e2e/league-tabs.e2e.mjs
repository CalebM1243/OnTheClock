/**
 * The League page on a phone (issue #1448): from the end of a long tab, another tab is one
 * tap away and starts under the stuck row, however slowly its answer comes; Back returns to
 * the same place; a jump stops below the row. The tabs come right under the header and say
 * the page's name; under More the title is the way back (issue #1689).
 *
 *   npm run build:dashboard && node tests/e2e/league-tabs.e2e.mjs
 *
 * OTC_SHOTS=<folder> also saves pictures. Nothing reaches the internet.
 */
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS;
const LEAGUE = "1180208371531350016";
const LIMIT_MS = 60_000;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, LIMIT_MS);

const json = (route, body) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });

async function open(browser, base, width, scheme, wait = 0) {
    const phone = width < 720;
    const context = await browser.newContext({
        viewport: { width, height: phone ? 664 : 768 },
        deviceScaleFactor: SHOTS ? 2 : 1,
        hasTouch: phone,
        isMobile: phone,
        colorScheme: scheme,
        reducedMotion: "reduce",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10_000);
    // What the page has asked for and not been answered, for settled().
    const waiting = new Set();
    page.on("request", (request) => waiting.add(request));
    page.on("response", (response) => waiting.delete(response.request()));
    page.on("requestfailed", (request) => waiting.delete(request));
    unanswered.set(page, waiting);
    await page.route("https://sleepercdn.com/**", (route) => route.abort());
    await page.route("https://a.espncdn.com/**", (route) => route.abort());
    await page.route("**/api/v1/**", async (route) => {
        if (wait > 0) await new Promise((done) => setTimeout(done, wait));
        const path = new URL(route.request().url()).pathname;
        if (path.endsWith("/lineup")) return json(route, lineupAdvice(false));
        if (path.startsWith("/api/v1/sleeper/users/"))
            return json(route, [{ leagueId: LEAGUE, name: "Office League", teams: 12 }]);
        if (path.endsWith("/waivers")) return json(route, waiverAdvice());
        return route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
    });
    await page.addInitScript((league) => {
        const store = globalThis.localStorage;
        store.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        store.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: league, username: "someone", name: "Office League" }),
        );
    }, LEAGUE);
    await page.goto(`${base}/league/`);
    await page.locator(".ot-tabbar").waitFor();
    return page;
}

const rowTop = (page) =>
    page.locator(".otl-stick").evaluate((el) => Math.round(el.getBoundingClientRect().top));
const scrollY = (page) => page.evaluate(() => Math.round(globalThis.scrollY));
/** A press where the tab stands. In WebKit `click()` first scrolls the page by the stuck
 * row's height, which no finger does. */
async function tab(page, name) {
    const button = page.locator(".ot-tabbar").getByRole("button", { name, exact: true });
    await button.waitFor();
    const { x, y, width, height } = await button.boundingBox();
    await page.mouse.click(x + width / 2, y + height / 2);
}
/** Each page's requests still to be answered. */
const unanswered = new WeakMap();
/** The named tab's answers are on the screen: its page is as tall as it will be. No loading
 * shape alone doesn't say so: some lines come with no shape before them, and one that came
 * after the scroll to the end took 290 px off the page (12-28). */
async function settled(page) {
    const waiting = unanswered.get(page);
    const until = Date.now() + 10_000;
    do {
        await page.waitForFunction(() => !document.querySelector(".ots-frame .ots-skel"));
        await page.waitForTimeout(150);
        await stood(page.locator(".otl-stick"));
        if (Date.now() > until) throw new Error(`the page never settled: ${waiting.size} asked`);
    } while (waiting.size > 0);
}
/** Until the page's height, its scroll and where `el` stands are the same over two frames. */
const stood = (el) =>
    el.evaluate(
        (node) =>
            new Promise((done) => {
                let last = "";
                let same = 0;
                const look = () => {
                    const { scrollHeight } = document.documentElement;
                    const top = node.getBoundingClientRect().top;
                    const now = `${scrollHeight} ${globalThis.scrollY} ${top}`;
                    same = now === last ? same + 1 : 0;
                    last = now;
                    if (same >= 2) done();
                    else globalThis.requestAnimationFrame(look);
                };
                globalThis.requestAnimationFrame(look);
            }),
    );
const shot = async (page, name) => {
    if (!SHOTS) return;
    mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: join(SHOTS, `${name}.png`) });
};
const toEnd = (page) => page.evaluate(() => globalThis.scrollTo(0, document.body.scrollHeight));

/** What stands at the top of the page, each by its top edge, and how often the page's name
 * is drawn there. */
const head = (page) =>
    page.evaluate(() => {
        // A title that is only heard is cut to one pixel by the box around it.
        const drawn = (el) => (el.closest(".ots-title") ?? el).getBoundingClientRect().height > 2;
        const top = (el) => Math.round(el?.getBoundingClientRect().top ?? -1);
        const title = document.querySelector("h1").textContent;
        const says = [...document.querySelectorAll("h1, .otl-tabs button, .otl-back span")];
        return {
            title,
            times: says.filter((el) => drawn(el) && el.textContent === title).length,
            titles: document.querySelectorAll("h1").length,
            first: document.querySelector("h1, h2, h3").matches("h1"),
            tabs: top(document.querySelector(".otl-stick")),
            back: document.querySelector(".otl-back")?.getBoundingClientRect().height ?? 0,
            card: top(
                [...document.querySelectorAll(".otl-stick ~ *, .otl-stick ~ * *")].find(
                    (el) => drawn(el) && el.matches(".ots-card, .otl-note"),
                ),
            ),
        };
    });

async function top(browser, base, scheme) {
    const page = await open(browser, base, 390, scheme);
    for (const name of ["This week", "Lineup", "Waivers", "Trades", "More"]) {
        await tab(page, name);
        await settled(page);
        const now = await head(page);
        const seen = `${scheme}, ${name}: ${JSON.stringify(now)}`;
        check(now.title === name && now.times === 1 && now.titles === 1, `named once, ${seen}`);
        check(now.first, `the title is the first heading, ${seen}`);
        // Trades opens with a sentence of its own, not a card.
        if (name !== "Trades") check(now.card > 0 && now.card <= 135, `card by 135 px, ${seen}`);
    }
    // Beside the mark stands the league's name, not ours, and it is the button that switches.
    const top = await page.evaluate(() => {
        const box = (el) => el.getBoundingClientRect();
        const pick = document.querySelector(".otl-headpick");
        const ours = box(document.querySelector(".ots-header .ot-brand-name")).width;
        const gap = box(pick).left - box(document.querySelector(".ots-header svg")).right;
        return { ours, gap, name: pick.querySelector("span").dataset.name };
    });
    check(
        top.ours <= 1 && top.gap >= 0 && top.gap < 16 && top.name !== "",
        `${scheme}: the header says the league (${JSON.stringify(top)})`,
    );
    // A 404 would say that the league is gone, which takes the page's place.
    await page.route("**/playoff-odds*", (route) => route.fulfill({ status: 503, body: "" }));
    await page.getByRole("button", { name: /Playoff odds/ }).click();
    await page.locator(".otl-back").waitFor();
    await settled(page);
    const under = await head(page);
    const seen = `${scheme}: ${JSON.stringify(under)}`;
    check(under.title === "Playoff odds" && under.times === 1, `under More, named once, ${seen}`);
    check(under.back >= 44, `the way back can be hit, ${seen}`);
    await shot(page, `phone-${scheme}-under-more`);
    // Very large letters on the narrowest phone: the title wraps and is never cut.
    await page.setViewportSize({ width: 320, height: 664 });
    await page.evaluate(() => (document.documentElement.style.fontSize = "200%"));
    await shot(page, `phone-${scheme}-under-more-320`);
    const over = await page.locator(".otl-back-title").evaluate((el) => {
        const words = document.createRange();
        words.selectNodeContents(el);
        const text = words.getBoundingClientRect();
        const row = el.closest("button").getBoundingClientRect();
        return Math.max(text.right - row.right, row.left - text.left, row.right - 320);
    });
    check(over <= 0.5, `${scheme}: the title is whole at 320 px and 200% text (${over})`);
    await page.evaluate(() => (document.documentElement.style.fontSize = ""));
    await page.setViewportSize({ width: 390, height: 664 });
    await page.getByRole("button", { name: "Back to More" }).click();
    check((await head(page)).title === "More", `${scheme}: it leads back to More`);
    // From 641 px (a phone on its side here) the title is drawn over the tabs, as before.
    await page.setViewportSize({ width: 641, height: 440 });
    check(
        await page.locator(".ots-title").evaluate((el) => el.offsetHeight > 20),
        "wide: title drawn",
    );
    await page.context().close();
}

async function phone(browser, base, scheme) {
    const page = await open(browser, base, 390, scheme);
    await tab(page, "Waivers");
    // The page follows the tap a moment later: not This week's answers.
    await page.getByRole("heading", { level: 1, name: "Waivers" }).waitFor();
    await settled(page);
    await shot(page, `phone-${scheme}-top`);
    await toEnd(page);
    await page.waitForFunction(() => document.querySelector(".otl-stick[data-stuck]") !== null);
    const left = await scrollY(page);
    check((await rowTop(page)) === 0, `${scheme}: at the end of Waivers the tabs are at the top`);
    await shot(page, `phone-${scheme}-end`);

    // Focus reaching a stuck tab, as a keyboard or a screen reader brings it, moves nothing.
    await page.locator(".ot-tabbar button").first().focus();
    check((await scrollY(page)) === left, `${scheme}: focus on a stuck tab leaves the page`);

    await tab(page, "Lineup");
    await page.getByRole("heading", { level: 1, name: "Lineup" }).waitFor();
    await settled(page);
    check((await rowTop(page)) === 0, `${scheme}: Lineup starts with the tabs at the top`);
    const first = await page
        .locator(".otl-stick ~ *")
        .first()
        .evaluate((el) => Math.round(el.getBoundingClientRect().top));
    check(first >= 40 && first < 120, `${scheme}: Lineup's own top is under the row (${first})`);
    await shot(page, `phone-${scheme}-switched`);

    await page.goBack();
    await page.waitForFunction((y) => Math.abs(globalThis.scrollY - y) < 2, left);
    check(true, `${scheme}: Back returns to the same place (${left})`);
    await settled(page); // before the last card is picked: Back asks again

    // A jump to a card: whatever scrolls something to the top leaves room for the row.
    const headings = page.locator(".ots-card h2");
    const last = headings.nth((await headings.count()) - 1);
    await stood(last);
    await last.evaluate((el) => el.scrollIntoView({ block: "start" }));
    await stood(last);
    const gap = await last.evaluate(
        (el) =>
            el.getBoundingClientRect().top -
            document.querySelector(".otl-stick").getBoundingClientRect().bottom,
    );
    check(gap >= 0, `${scheme}: a jump shows the card's heading below the row (${gap})`);

    await page.setViewportSize({ width: 320, height: 664 });
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth > 321);
    check(!sideways, `${scheme}: nothing sticks out sideways at 320 px`);
    await page.context().close();
}

/** Answers that come after the tap: the short loading page grows under the scroll. With
 * `anchoring` off, as in a browser that has no scroll anchoring (older Safari). */
async function slowAnswers(browser, base, anchoring) {
    const how = anchoring ? "slow answers" : "slow answers, no scroll anchoring";
    const page = await open(browser, base, 390, "dark", 400);
    await settled(page);
    if (!anchoring)
        await page.addStyleTag({ content: "html, body { overflow-anchor: none !important; }" });
    const to = async (y) => {
        await page.evaluate((top) => globalThis.scrollTo(0, top), y);
        await page.waitForFunction(() => document.querySelector(".otl-stick[data-stuck]") !== null);
    };
    /** Where the page rests once the answers are in. */
    const rests = async () => {
        await page.waitForTimeout(600);
        await settled(page);
        return await scrollY(page);
    };
    const top = await page.locator(".otl-stick").evaluate((el) => {
        return Math.round(el.getBoundingClientRect().top + globalThis.scrollY);
    });
    const near = (y, wanted) => Math.abs(y - wanted) <= 2;
    await to(700);
    await tab(page, "Waivers");
    const waivers = await rests();
    check(near(waivers, top), `${how}: Waivers starts at its top (${waivers}, want ${top})`);
    await to(900);
    // Two quick taps: the second one's scroll outlives the first one's.
    await tab(page, "This week");
    await tab(page, "Lineup");
    const lineup = await rests();
    check(near(lineup, top), `${how}: so does Lineup after two quick taps (${lineup})`);
    // The tap in between opens nothing when the next one comes before its page is drawn.
    await page.goBack();
    const between = await page.evaluate(() => history.state["ontheclock-league-tab"]);
    if (between !== "waivers") await page.goBack();
    const back = await rests();
    check(near(back, 900), `${how}: Back returns to the place left (${back}, want 900)`);
    await page.context().close();
}

/** Another page and back, or a reload: the page starts again, short, and its answers come late. */
async function comeBack(browser, base) {
    const page = await open(browser, base, 390, "dark", 400);
    await tab(page, "Waivers");
    await settled(page);
    for (const how of ["Back from another page", "Back after a tapped link", "a reload"]) {
        await page.evaluate(() => globalThis.scrollTo(0, 900));
        await page.waitForFunction(() => history.state["ontheclock-place"] === scrollY);
        if (how === "a reload") await page.reload();
        else if (how === "Back after a tapped link") {
            // Not the same as an address opened: in Safari the page gone back from can then
            // write over the entry gone back to.
            await page.evaluate(() => {
                const link = document.createElement("a");
                link.href = "/guide/";
                document.body.append(link);
                link.click();
            });
            await page.waitForURL("**/guide/");
            await page.waitForFunction(() => document.querySelector("#app [data-boot]") === null);
            await page.goBack();
        } else {
            await page.goto(`${base}/privacy/`);
            await page.goBack();
        }
        await page.locator(".ot-tabbar").waitFor();
        await page.waitForTimeout(1200);
        await settled(page);
        const title = await page.locator("h1").first().innerText();
        const at = await scrollY(page);
        check(title === "Waivers" && Math.abs(at - 900) <= 2, `${how}: ${title} at ${at}`);
    }
    await page.context().close();
}

async function laptop(browser, base, scheme) {
    const page = await open(browser, base, 1366, scheme);
    await tab(page, "Waivers");
    await settled(page);
    await toEnd(page);
    const position = await page
        .locator(".otl-stick")
        .evaluate((el) => globalThis.getComputedStyle(el).position);
    check(position === "static", `${scheme}: on a laptop the row scrolls away as before`);
    await shot(page, `laptop-${scheme}-end`);
    await page.context().close();
}

/** One touch event on what lies at the point, as a finger sends it. */
const touch = (page, type, x, y) =>
    page.evaluate(
        ([kind, atX, atY]) => {
            const target = document.elementFromPoint(atX, atY) ?? document.body;
            const at = { identifier: 1, clientX: atX, clientY: atY, target };
            const event = new Event(kind, { bubbles: true, cancelable: true });
            const down = kind === "touchend" ? [] : [at];
            Object.defineProperty(event, "touches", { value: down });
            target.dispatchEvent(event);
        },
        [type, x, y],
    );

/** A sideways drag from the middle of `at` to the left. */
async function drag(page, at) {
    const box = await at.boundingBox();
    const y = box.y + box.height / 2;
    const x = box.x + box.width / 2 + 60;
    await touch(page, "touchstart", x, y);
    for (let i = 1; i <= 8; i++) await touch(page, "touchmove", x - 25 * i, y + 1);
    await touch(page, "touchend", x - 200, y);
}

/** A 12-team league on a Sunday: the other scores as a row of cards after the starters
 * (issue #1962), which a finger scrolls without leaving the tab. */
async function scores(browser, base) {
    const side = (id, points) => ({
        teamId: String(id),
        name: id === 1 ? "Your team" : `Gridiron Gurus ${id}`,
        points,
        left: 3,
    });
    const advice = lineupAdvice(false);
    advice.around = {
        games: [1, 3, 5, 7, 9, 11].map((id) => ({
            first: side(id, 80 + id),
            second: side(id + 1, 70 + id),
        })),
        ranked: [],
        idle: [],
        asOf: null,
        before: false,
    };
    advice.live = {
        points: 41.2,
        opponentPoints: 38.9,
        left: 5,
        opponentLeft: 4,
        rough: false,
        unscored: false,
        ended: false,
        known: true,
        asOf: null,
    };
    const page = await open(browser, base, 390, "dark");
    await page.route("**/api/**/lineup*", (route) => json(route, advice));
    await page.reload();
    const strip = page.locator(".otl-strip");
    await strip.waitFor();
    await settled(page);
    // Scrolled to just past the starters.
    await page.evaluate(() => {
        const row = document.querySelector(".otl-strip").getBoundingClientRect();
        globalThis.scrollBy(0, row.bottom - globalThis.innerHeight + 80);
    });
    const seen = await page.evaluate(
        () =>
            [...document.querySelectorAll(".otl-strip > li")].filter((card) =>
                [...card.querySelectorAll(".otl-tile-pts")].every((score) => {
                    const box = score.getBoundingClientRect();
                    return (
                        box.right <= globalThis.innerWidth &&
                        box.top >= 0 &&
                        box.bottom <= globalThis.innerHeight
                    );
                }),
            ).length,
    );
    check(seen >= 2, `two other games' scores show without a tap (${seen})`);
    await shot(page, "phone-scores");
    await drag(page, strip);
    await page.waitForTimeout(400);
    check((await head(page)).title === "This week", "a drag on the score cards keeps the tab");
    await page.evaluate(() => globalThis.scrollTo(0, 0));
    await drag(page, page.locator(".otl-match"));
    await page.getByRole("heading", { level: 1, name: "Lineup" }).waitFor();
    check(true, "the same drag over the score card opens the tab beside");
    await page.context().close();
}

const server = await serve(join(root, "dist/dashboard"));
const browser = await launchBrowser();
try {
    const base = `http://127.0.0.1:${server.address().port}`;
    for (const scheme of ["dark", "light"]) {
        await top(browser, base, scheme);
        await phone(browser, base, scheme);
        await laptop(browser, base, scheme);
    }
    await scores(browser, base);
    await comeBack(browser, base);
    for (const anchoring of [true, false]) await slowAnswers(browser, base, anchoring);
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
console.log("e2e: passed");
