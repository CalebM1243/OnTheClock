// The Draft page when no draft is running (issue #1832), in Chromium on a computer (1366 and
// 1920 px) and a phone: before a draft, and after one with and without a kept grade. On a
// computer everything under the title keeps to two column edges and no card has an empty
// half; signed in with Google and on Sleeper, the page shows neither "Signed in as" nor the
// ESPN paragraph; on an access key the key field (the way out) is still there.
//
//   npm run build:dashboard && node tests/e2e/draft-between.e2e.mjs [screenshot-dir]
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];
const ID = "1190000000000000101";
const DRAFT = Date.UTC(2027, 7, 29, 0, 0);
const GOOGLE = { google: true, signedIn: true, email: "casey@example.com" };
const league = JSON.stringify({ leagueId: ID, username: "casey", name: "Sunday Crew" });
const setup = (slot) =>
    JSON.stringify({
        source: { kind: "sleeper", id: ID },
        platform: "sleeper",
        teams: 12,
        scoring: "ppr",
        scoringChecked: true,
        settingsRead: true,
        formatRead: true,
        slot,
    });
const ready = (drafted) =>
    JSON.stringify({
        facts: {
            [`sleeper:${ID}`]: {
                dateMs: drafted ? null : DRAFT,
                readAt: Date.UTC(2027, 7, 14),
                drafted,
            },
        },
    });
/** As draft-record-store.ts names an account. */
function whoKey(email) {
    let hash = 0x811c9dc5;
    for (const letter of email) hash = Math.imul(hash ^ letter.codePointAt(0), 0x01000193) >>> 0;
    return hash.toString(16);
}
const PICKS = ["Ann Able", "Bo Baker", "Cy Carter", "Di Dunn", "Ed Early", "Flo Finn"].map(
    (name, i) => ({ at: `${i + 1}.03`, id: `e2e-${i}`, name, pos: "WR", team: null }),
);
const record = JSON.stringify([
    {
        league: `sleeper:${ID}`,
        season: "2027",
        who: whoKey(GOOGLE.email),
        draftId: "777",
        grade: "A-",
        tone: "a",
        place: 1,
        teams: 12,
        notes: [],
        picks: PICKS,
        at: DRAFT,
    },
]);
const saved = (slot, drafted, more = {}) => ({
    "ontheclock.league.v1": league,
    "ontheclock.setup.v1": setup(slot),
    "ontheclock.ready.v1": ready(drafted),
    ...more,
});
const KEY = { "ontheclock.dashboard.v1": JSON.stringify({ token: "k".repeat(24), slots: {} }) };
const SCENES = {
    "before, no spot": { store: saved(0, false), status: "pre_draft", now: "2027-08-14T15:00Z" },
    "before, with the board and another draft": {
        store: saved(3, false),
        status: "pre_draft",
        now: "2027-08-14T15:00Z",
        slot: 3,
        others: true,
    },
    "after, no grade kept": {
        store: saved(3, true),
        status: "in_season",
        now: "2027-09-21T15:00Z",
    },
    "after, with the grade": {
        store: saved(3, true, { "ontheclock.draft-record.v1": record }),
        status: "in_season",
        now: "2027-08-30T15:00Z",
    },
    "before, on an access key": {
        store: saved(0, false, KEY),
        status: "pre_draft",
        now: "2027-08-14T15:00Z",
        me: { google: false, signedIn: false, email: null },
    },
};

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

function listed(scene) {
    const one = (leagueId, name, draftId, start) => ({
        leagueId,
        name,
        status: start === null ? scene.status : "pre_draft",
        draftId,
        draftStart: start,
        teams: 12,
        season: "2027",
        formatName: "PPR",
        guillotine: false,
        lastSeason: false,
        previousLeagueId: null,
    });
    const first = one(ID, "Sunday Crew", "777", scene.status === "pre_draft" ? DRAFT : null);
    const second = one("1190000000000000202", "College Friends", "888", DRAFT + 3 * 86_400_000);
    return scene.others ? [first, second] : [first];
}

async function open(browser, base, scene, settings, before) {
    const context = await browser.newContext({
        ...settings,
        timezoneId: "America/Chicago",
        locale: "en-US",
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.clock.setFixedTime(new Date(scene.now));
    await page.route("**/auth/me", (route) => route.fulfill({ json: scene.me ?? GOOGLE }));
    await page.route("**/api/v1/**", (route) => {
        const url = route.request().url();
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        if (url.includes("/users/")) return route.fulfill({ json: listed(scene) });
        if (url.includes(`/sleeper/leagues/${ID}`))
            return route.fulfill({
                json: {
                    status: scene.status,
                    draftId: "777",
                    name: "Sunday Crew",
                    draftSlot: scene.slot ?? null,
                    draftStart: DRAFT,
                    draftStatus: scene.status === "pre_draft" ? "pre_draft" : "complete",
                    hasPlayers: scene.status !== "pre_draft",
                },
            });
        const own = scene.answers && Object.keys(scene.answers).find((end) => url.includes(end));
        if (own) return route.fulfill({ json: scene.answers[own] });
        if (url.includes("draft-reading")) return route.fulfill({ json: {} });
        return route.fulfill({ status: 404, json: {} });
    });
    // Pictures of players come from other sites: none is asked for.
    await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
    await page.addInitScript((kept) => {
        globalThis.localStorage.setItem("ontheclock.front.signedin.v1", "1");
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
    }, scene.store);
    await before?.(page);
    await page.goto(`${base}/`, { waitUntil: "load" });
    await page.locator(".otd-lobby :is(.otd-lead, .otd-done)").waitFor();
    await page.locator(".otd-privacy").waitFor();
    // The ESPN drafts were asked for and answered; anything they add is on the page now.
    await page.waitForTimeout(400);
    return { context, page };
}

/** Where everything under the title stands, and how much of each card's right half is used. */
function measure() {
    const lobby = document.querySelector(".otd-lobby");
    const frame = lobby.getBoundingClientRect();
    const seen = (e) => e.getClientRects().length > 0 && e.checkVisibility();
    const parts = [...lobby.children].filter(seen).map((part) => {
        const box = part.getBoundingClientRect();
        // The furthest right anything inside it is drawn: text, a button, a picture.
        let reach = box.left;
        const walk = document.createTreeWalker(part, 4); // 4: text nodes only;
        const range = document.createRange();
        for (let node = walk.nextNode(); node !== null; node = walk.nextNode()) {
            if (node.textContent.trim() === "" || !node.parentElement.checkVisibility()) continue;
            range.selectNodeContents(node);
            for (const rect of range.getClientRects()) reach = Math.max(reach, rect.right);
        }
        for (const drawn of part.querySelectorAll("a.ot-btn, button, .otd-order span, img, svg"))
            if (seen(drawn)) reach = Math.max(reach, drawn.getBoundingClientRect().right);
        return {
            name: part.className || part.tagName,
            card: part.classList.contains("ots-card") && !part.classList.contains("otd-other"),
            left: Math.round(box.left - frame.left),
            right: Math.round(frame.right - box.right),
            top: Math.round(box.top),
            bottom: Math.round(box.bottom),
            width: Math.round(box.width),
            used: (reach - box.left) / box.width,
        };
    });
    return { width: Math.round(frame.width), parts, said: lobby.innerText };
}

const part = (found, name) => found.parts.find((p) => p.name.split(" ").includes(name));

/** One of the drafts that "Play it out" plays. */
const run = (n) => ({
    picks: [1, 2, 3, 4, 5, 6].map((round) => ({
        pickNo: (round - 1) * 12 + 5,
        round,
        playerId: String(round * 10 + n),
        name: `${PICKS[round - 1].name} ${["I", "II", "III"][n]}`,
        position: ["RB", "WR", "TE"][n],
        nflTeam: "KC",
    })),
});
/** One way to start, as "Compare ways to start" is answered. */
const start = (opening, behind, turns = ["WR", "RB", "WR", "TE", "RB"]) => ({
    opening,
    there: 24,
    behind,
    turns: [opening, ...turns].map((position, i) => ({
        pickNo: i * 12 + 5,
        round: i + 1,
        position,
        times: i === 0 ? 384 : 290 - i * 20,
        of: 384,
        players: ["I", "II", "III"].map((n, j) => ({
            playerId: `${String(i)}${position}${n}`,
            name: `${PICKS[i].name}-${PICKS[(i + 2) % 6].name.split(" ")[1]} ${n}`,
            position,
            nflTeam: "KC",
            times: 150 - i * 10 - j * 45,
        })),
    })),
});
/** Everything else of the page is there too, with no order yet: "Your first six rounds" asks
 * the spot, and this browser can take alerts, so the list ends with the reminder. */
const UNORDERED = {
    ...SCENES["before, no spot"],
    answers: {
        "/keepers/sleeper/": {
            league: {
                teams: 12,
                scoring: "ppr",
                lineup: "1qb",
                flex: 1,
                bench: 6,
                kicker: true,
                tePremium: 0,
                passTd: 4,
                draftType: "snake",
                budget: 200,
                slot: null,
                draftDate: DRAFT,
                drafted: false,
            },
            players: [],
        },
        "/api/v1/alerts": { available: true, publicKey: "BA", draftReminders: false },
        "/board?": {
            season: "2027",
            teams: 12,
            ppr: 1,
            historyDays: 3,
            replacement: {},
            players: PICKS.map(({ name }, i) => ({
                playerId: String(5000 + i),
                name,
                position: "WR",
                team: "KC",
                points: 300 - i,
                value: 100 - i,
                valueRank: i + 1,
                overallTier: 1,
                positionTier: 1,
                adp: i + 1.4,
                adpGap: 0,
                label: null,
                adpChange: null,
                injury: null,
                bye: null,
            })),
            adpDays: 8,
            source: "madeup",
            passTd: 4,
            superflex: false,
            listField: "adp_ppr",
            unread: false,
            researchUsed: false,
        },
        [`/practice/leagues/${ID}`]: { teams: [{ teamId: "1", name: "casey" }] },
        "/practice/first-rounds": {
            state: "done",
            done: 3,
            total: 3,
            rounds: 6,
            runs: [0, 1, 2].map(run),
        },
        "/practice/starts": {
            state: "done",
            done: 24,
            total: 24,
            tries: 16,
            playedAt: "2027-08-25T14:00:00Z",
            message: null,
            leftOut: [],
            starts: [start("RB", 0), start("WR", 4), start("QB", 41), start("TE", 52)],
        },
    },
};

/** The same four days before, with a long list of things to do beside the card. */
const LONG = {
    ...UNORDERED,
    now: "2027-08-25T15:00Z",
    answers: {
        ...UNORDERED.answers,
        "/draft-reading": { espn: null, sleeper: null },
        "/board/notes": [],
        "/plans/": { rounds: [] },
    },
};

/** Where the words, box and button of "Your first six rounds" start (#3217), and the reminder
 * at the end of the list: its box, its words and the line under them (#3236). */
function measurePrep() {
    const drawn = (node) => {
        const range = document.createRange();
        range.selectNodeContents(node);
        return range.getBoundingClientRect();
    };
    const box = (selector) => document.querySelector(selector).getBoundingClientRect();
    const first = document.querySelector(".otl-first");
    const spot = document.createRange();
    spot.selectNode(first.querySelector("label").firstChild);
    return {
        edges: [...first.querySelectorAll("h2, p, .ot-btn"), spot].map((e) =>
            Math.round(e.getBoundingClientRect().left),
        ),
        tick: box(".ots-ready-remind input"),
        words: drawn(document.querySelector(".ots-ready-remind label span")),
        hint: drawn(document.querySelector(".ots-ready-hint")),
        lead: box(".otd-lead"),
        go: box(".otd-lead-go"),
        first: first.getBoundingClientRect(),
        left: box(".otd-left"),
        around: box(".otl-around"),
    };
}

/** The other way to look at the card: four starts from the person's spot, one of them opened. */
async function checkWays(page, what, shot) {
    const card = page.getByRole("region", { name: "Your first six rounds" });
    await card.getByRole("button", { name: "Compare ways to start" }).click();
    await card.getByRole("button", { name: "Compare", exact: true }).click();
    await card.locator(".otl-ways").waitFor();
    await shot("ways");
    const back = card.getByRole("button", { name: /^Running back first/ });
    const closed = await page.evaluate(() =>
        [...document.querySelectorAll(".otl-way-open")].map((row) => ({
            height: row.getBoundingClientRect().height,
            faces: new Set(
                [...row.querySelectorAll(".otl-way-strip .op-pic")].map((pic) =>
                    Math.round(pic.getBoundingClientRect().top),
                ),
            ).size,
        })),
    );
    check(
        closed.length === 4 && closed.every((row) => row.faces === 1 && row.height >= 44),
        `${what}: four starts, each with its six faces on one line`,
    );
    await back.click();
    check(
        (await back.getAttribute("aria-expanded")) === "true" &&
            (await card.locator(".otl-way-more li").count()) === 6,
        `${what}: a start opens to its six rounds`,
    );
    await shot("way");
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    check(wide <= page.viewportSize().width, `${what}: compared, nothing runs off (${wide})`);
}

/** The page of the week before the draft, all of it. */
async function checkPrep(browser, base, what, settings, scene = UNORDERED) {
    const { context, page } = await open(browser, base, scene, settings, async (page) => {
        // The card is there before what goes under it.
        await page.route("**/DraftPrep-*.js", async (route) => {
            await new Promise((resolve) => setTimeout(resolve, 1200));
            await route.fallback();
        });
    });
    const button = page.locator(".otd-lead-go");
    const before = (await button.boundingBox()).y;
    await page.getByRole("region", { name: "Your first six rounds" }).waitFor();
    await page.getByLabel("Remind me before my drafts").waitFor();
    await page.waitForTimeout(300);
    const shot = async (name) => {
        if (shots)
            await page.screenshot({ path: join(shots, `${name}-${what}.png`), fullPage: true });
    };
    await shot("prep");
    const at = JSON.parse(JSON.stringify(await page.evaluate(measurePrep)));
    check(
        at.edges.length > 3 && new Set(at.edges).size === 1,
        `${what}: "Your first six rounds" has one left edge (${at.edges})`,
    );
    check(
        at.tick.right <= at.words.left && at.tick.top < at.words.bottom,
        `${what}: the reminder's box stands before its words`,
    );
    check(at.hint.top >= at.words.bottom, `${what}: nothing is printed over the reminder`);
    check(at.go.top === before, `${what}: the card's buttons stay where they were drawn`);
    if (at.left.left > at.lead.right) {
        const below = Math.round(at.first.top - at.lead.bottom);
        check(
            below === 16 && at.first.left === at.lead.left,
            `${what}: the rounds stand right under the card (${below})`,
        );
        const beside = scene === LONG ? at.first.bottom : at.lead.bottom;
        check(
            Math.abs(at.left.bottom - beside) < 1,
            `${what}: the list ends where ${scene === LONG ? "the rounds end" : "the card ends"}`,
        );
        const room = Math.round(at.lead.bottom - at.go.bottom);
        check(room < 100, `${what}: no empty half in the card (${room})`);
        check(
            Math.round(at.around.top - at.left.bottom) === 16,
            `${what}: who goes first stands right under the list`,
        );
    }
    await page.getByLabel("Your draft spot").selectOption("5");
    await page.getByRole("button", { name: "Play it out" }).click();
    await page.locator(".otl-first-rounds").waitFor();
    await shot("played");
    const wide = await page.evaluate(() => document.documentElement.scrollWidth);
    check(wide <= page.viewportSize().width, `${what}: played out, nothing runs off (${wide})`);
    await checkWays(page, what, shot);
    await context.close();
}

/** On a computer: two column edges, no card with an empty half. */
function checkWide(found, what) {
    const gap = 16;
    const half = Math.round((found.width - gap) / 2);
    const second = half + gap;
    for (const p of found.parts) {
        const starts = Math.abs(p.left) <= 1 || Math.abs(p.left - second) <= 1;
        const ends = Math.abs(p.right) <= 1 || Math.abs(p.right - second) <= 1;
        // The line under the title is a sentence: it starts at the edge and ends where it ends.
        const sentence = p.name === "P";
        check(
            starts && (ends || sentence),
            `${what}: "${p.name}" keeps to the two column edges (${p.left} to ${found.width - p.right} of ${found.width})`,
        );
        if (p.card)
            check(
                p.used > 0.5,
                `${what}: card "${p.name}" uses more than half its width (${Math.round(p.used * 100)}%)`,
            );
    }
    const fold = part(found, "otd-other");
    const links = part(found, "otd-privacy");
    check(
        fold.left === 0 && fold.width <= half + 1,
        `${what}: the link box's line is the left column`,
    );
    check(
        Math.abs(links.left - second) <= 1 && links.right === 0,
        `${what}: the two link rows are as wide as the right column`,
    );
}

/** How far the page moves (layout shift) while the list of leagues is on its way and when it
 * arrives with no draft to follow (issue #1920): what stands under the waiting card is unseen
 * until then, so its change of columns is not a jump. */
async function shiftWithNothingToFollow(browser, base, settings, kept, waiting = true) {
    const context = await browser.newContext({ ...settings, serviceWorkers: "block" });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.route("**/auth/me", (route) =>
        route.fulfill({ json: { google: false, signedIn: false, email: null } }),
    );
    await page.route("**/api/v1/**", async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 600));
        const url = route.request().url();
        if (url.includes("/espn/feeds/mine")) return route.fulfill({ json: { feeds: [] } });
        return route.fulfill({ json: url.includes("/users/") ? [] : {} });
    });
    await page.addInitScript((kept) => {
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
        globalThis.shifted = 0;
        new globalThis.PerformanceObserver((list) => {
            for (const entry of list.getEntries()) globalThis.shifted += entry.value;
        }).observe({ type: "layout-shift", buffered: true });
    }, kept);
    await page.goto(`${base}/`, { waitUntil: "load" });
    if (waiting) {
        await page.locator(".otd-setup .ots-skel").waitFor();
        await page.locator(".otd-setup:not(:has(.ots-skel)) .otd-privacy").waitFor();
    } else {
        // No league: nothing waits but the line about ESPN, which arrives by itself.
        await page.getByText("In an ESPN league?").waitFor({ state: "visible" });
    }
    await page.waitForTimeout(800);
    const shifted = await page.evaluate(() => globalThis.shifted);
    await context.close();
    return shifted;
}

const browser = await launchBrowser();
const server = await serve(join(root, "dist/dashboard"));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const width of [1366, 1920]) {
        for (const [name, scene] of Object.entries(SCENES)) {
            const what = `${width} px, ${name}`;
            const { context, page } = await open(browser, base, scene, {
                viewport: { width, height: 900 },
            });
            const found = await page.evaluate(measure);
            checkWide(found, what);
            if (name === "before, no spot") {
                const lead = part(found, "otd-lead");
                const left = part(found, "otd-left");
                check(
                    lead.top === left.top && lead.bottom === left.bottom && lead.left < left.left,
                    `${what}: the draft's card and "left to do" stand side by side, equally tall`,
                );
                check(/Draft in\s*14\s*days/.test(found.said), `${what}: "Draft in 14 days"`);
                check(
                    (await page.locator(".otd-other").getAttribute("open")) === null,
                    `${what}: the link box is closed`,
                );
            }
            if (name === "after, with the grade") {
                const sides = await page.evaluate(() => {
                    const at = (selector) =>
                        document.querySelector(selector).getBoundingClientRect();
                    const card = at(".otd-record");
                    const middle = card.left + card.width / 2;
                    return {
                        grade: at(".otd-grade").right < middle,
                        button: at(".otd-record > .ot-btn").right < middle,
                        picks: at(".otd-faces").left >= middle - 1,
                    };
                });
                check(
                    sides.grade && sides.button && sides.picks,
                    `${what}: the grade and the button left, the first picks right`,
                );
            }
            if (scene.me === undefined) {
                check(!/Signed in as|Sign out/.test(found.said), `${what}: no "Signed in as" line`);
                check(!found.said.includes(GOOGLE.email), `${what}: the email is not shown`);
                check(!/ESPN|extension/.test(found.said), `${what}: nothing about ESPN`);
            } else {
                check(
                    (await page.getByLabel("Access key").inputValue()) !== "",
                    `${what}: the key in use is still shown, to change or clear`,
                );
            }
            await context.close();
        }
    }
    for (const [what, settings] of [
        ["1366 px", { viewport: { width: 1366, height: 768 } }],
        ["phone", PHONE],
    ]) {
        const chosen = { "ontheclock.league.v1": league, ...KEY };
        const shifted = await shiftWithNothingToFollow(browser, base, settings, chosen);
        check(shifted < 0.01, `${what}: no jump when no draft is listed (${shifted.toFixed(3)})`);
        const bare = await shiftWithNothingToFollow(browser, base, settings, KEY, false);
        check(bare < 0.01, `${what}: no jump on a key with no league (${bare.toFixed(3)})`);
    }
    for (const colorScheme of ["light", "dark"]) {
        const wide = { viewport: { width: 1440, height: 900 }, colorScheme };
        await checkPrep(browser, base, `laptop-${colorScheme}`, wide);
        await checkPrep(browser, base, `laptop-long-${colorScheme}`, wide, LONG);
        await checkPrep(browser, base, `phone-${colorScheme}`, { ...PHONE, colorScheme });
    }
    // A phone: one column as before, with the same two lines gone.
    for (const name of ["before, no spot", "after, with the grade"]) {
        const { context, page } = await open(browser, base, SCENES[name], PHONE);
        const found = await page.evaluate(measure);
        const what = `phone, ${name}`;
        check(
            found.parts.every((p) => p.left === 0 && p.right >= 0),
            `${what}: one column, nothing wider than it`,
        );
        const tops = found.parts.map((p) => p.top);
        check(
            tops.every((at, i) => i === 0 || at >= tops[i - 1]),
            `${what}: read top to bottom`,
        );
        check(!/Signed in as|ESPN/.test(found.said), `${what}: no "Signed in as", nothing on ESPN`);
        if (name === "after, with the grade") {
            const order = await page.evaluate(() => {
                const y = (selector) =>
                    document.querySelector(selector).getBoundingClientRect().top;
                return [".otd-grade", ".otd-faces", ".otd-record > .ot-btn", ".otd-every"].map(y);
            });
            check(
                order.every((at, i) => i === 0 || at > order[i - 1]),
                `${what}: grade, first picks, button, every pick, in that order`,
            );
        }
        await context.close();
    }
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
    clearTimeout(watchdog);
}
