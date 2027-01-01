// A practice draft with the keyboard alone, in a real Chromium (#1202): the recommended
// pick is a few Tab presses away on every turn, focus is never lost to the page, "New
// draft" asks and gives focus back, the search says how many players are left, and the
// setup choices move with the arrow keys.
//
//   npm run build:dashboard && node tests/e2e/practice-keyboard.e2e.mjs
//
// Nothing here reaches the internet. The run is stopped after two minutes.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { practicePlayers, practiceState } from "./league-fixture.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const WAIT = 20_000;
// From the top of the page every player in the advice is a stop before the button (his
// picture opens him, #2001). From the heading, where a new draft starts, it is one press.
const MOST_TABS = 22;
const SIZES = [
    ["laptop", { width: 1366, height: 768 }],
    ["phone", { width: 390, height: 844 }],
];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** The stand-in channel's board holds 2 picks, so the page's draft says the same. */
const DRAFT = (yourTurn, picks) => ({
    ...practiceState(),
    slot: 2,
    managerId: "m2",
    picksMade: 2 + picks,
    yourTurn,
    clock: { ...practiceState().clock, pickNo: 3, slot: 2, managerId: "m2" },
});

async function open(browser, base, viewport) {
    const page = await browser.newPage({ viewport });
    page.setDefaultTimeout(WAIT);
    const state = { picks: 0 };
    await page.route("**/api/v1/practice/**", (route) => {
        const url = new URL(route.request().url());
        if (url.pathname.endsWith("/players")) {
            const q = (url.searchParams.get("q") ?? "").toLowerCase();
            const players = practicePlayers().players ?? practicePlayers();
            const list = Array.isArray(players) ? players : [];
            return json(
                route,
                Array.isArray(practicePlayers())
                    ? list.filter((p) => p.name.toLowerCase().includes(q))
                    : { players: list.filter((p) => p.name.toLowerCase().includes(q)) },
            );
        }
        if (url.pathname.endsWith("/pick")) {
            state.picks += 1;
            // After the pick the turn passes, and a moment later it is the person's again.
            return json(route, DRAFT(false, 0));
        }
        return json(route, DRAFT(true, 0));
    });
    await page.goto(`${base}/practice/index.html`);
    await page.evaluate((id) => {
        globalThis.localStorage.setItem("ontheclock.practice.v1", id);
    }, practiceState().draftId);
    await page.reload();
    await page.locator(".otp-advice .otc-body").waitFor();
    await page.locator(".otp-advised button").waitFor();
    return { page, state };
}

const active = (page) =>
    page.evaluate(() => {
        const a = document.activeElement;
        return a === null || a === document.body
            ? "body"
            : `${a.tagName.toLowerCase()}${a.id ? `#${a.id}` : ""}${a.className && typeof a.className === "string" ? `.${a.className.split(" ")[0]}` : ""}`;
    });

/** How many presses of `key` reach the recommended button (null when more than `most`). */
async function pressesToButton(page, key, most) {
    for (let n = 1; n <= most; n += 1) {
        await page.keyboard.press(key);
        const there = await page.evaluate(
            () =>
                document.activeElement?.closest(".otp-advised") !== null &&
                document.activeElement?.tagName === "BUTTON",
        );
        if (there) return n;
    }
    return null;
}

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
});
const { server } = standInServer(recorded, {
    staticDir: join(root, "dist/dashboard"),
    notes: [],
});
await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}`;
try {
    for (const [name, viewport] of SIZES) {
        const { page, state } = await open(browser, base, viewport);
        check(
            (await active(page)) === "h1#otp-heading",
            `${name}: the draft opens with focus on its heading`,
        );
        check(
            (await page.evaluate(() => {
                const advice = document.querySelector(".otp-advice");
                const board = document.querySelector(".otp-board");
                return Boolean(
                    advice.compareDocumentPosition(board) &
                    globalThis.Node.DOCUMENT_POSITION_FOLLOWING,
                );
            })) === true,
            `${name}: the advice comes before the board in the page`,
        );
        const said = await page.evaluate(
            () =>
                [
                    ...document.querySelectorAll(
                        '[role="status"], [aria-live]:not([aria-live="off"])',
                    ),
                ].filter((el) => /on the clock/i.test(el.textContent ?? "")).length,
        );
        check(said === 1, `${name}: one live region says "on the clock" (${said})`);
        // Three turns. Each starts the way a person comes to the page: focus on the heading
        // (the draft just opened; the advice is the stop before it) or at the top of the page.
        for (let turn = 1; turn <= 3; turn += 1) {
            if (turn > 1) {
                await page.reload();
                await page.locator(".otp-advised button").waitFor();
            }
            const fromTop = turn === 2;
            if (fromTop) {
                await page.evaluate(() => {
                    document.activeElement?.blur();
                    const start = document.createElement("span");
                    start.tabIndex = -1;
                    document.body.prepend(start);
                    start.focus();
                });
            } else {
                check(
                    (await active(page)) === "h1#otp-heading",
                    `${name}, turn ${turn}: focus is on the heading`,
                );
            }
            const presses = await pressesToButton(page, fromTop ? "Tab" : "Shift+Tab", MOST_TABS);
            check(
                presses !== null,
                `${name}, turn ${turn}: the button is ${presses} ${fromTop ? "Tab" : "Shift+Tab"} away`,
            );
            await page.keyboard.press("Enter");
            await page.waitForFunction(() => document.querySelector(".otp-advised") === null);
            check(state.picks === turn, `${name}, turn ${turn}: Enter drafts the advised player`);
            await page
                .waitForFunction(() => document.activeElement?.id === "otp-turn", null, {
                    timeout: 3000,
                })
                .catch(() => undefined);
            const where = await active(page);
            check(
                where.startsWith("div#otp-turn"),
                `${name}, turn ${turn}: focus is on the turn line (${where})`,
            );
        }
        await page.close();
    }
    // A pick the server turns away leaves focus on its button, ready for another try.
    const { page: failed } = await open(browser, base, SIZES[0][1]);
    await failed.route("**/pick", async (route) => {
        await new Promise((done) => setTimeout(done, 400));
        await json(route, { detail: "not now" }, 500);
    });
    await failed.locator(".otp-advised button").focus();
    await failed.keyboard.press("Enter");
    await failed.locator(".otp-advised button[aria-disabled='true']").waitFor();
    await failed.locator(".otd-problem").waitFor();
    check(
        await failed
            .locator(".otp-advised button[aria-disabled='false']")
            .evaluate((button) => button === document.activeElement),
        "a pick that fails leaves focus on the recommended button",
    );
    await failed.close();
    // Drafting from the list of players switches its buttons off: focus isn't lost with them.
    const { page: list } = await open(browser, base, SIZES[0][1]);
    await list.locator(".otp-players button:not(.ot-tap, .otc-star)").first().focus();
    await list.keyboard.press("Enter");
    await list.waitForFunction(() => document.activeElement?.id === "otp-turn");
    check(true, "drafting from the list leaves focus on the turn line");
    await list.close();
    const { page } = await open(browser, base, SIZES[0][1]);
    // New draft asks, and Stay and Escape give focus back.
    await page.getByRole("button", { name: "New draft" }).focus();
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.activeElement?.getAttribute("role") === "group");
    check(true, "New draft: the question has focus");
    await page.getByRole("button", { name: "Stay" }).focus();
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.activeElement?.textContent === "New draft");
    check(
        (await active(page)).startsWith("button") &&
            (await page.evaluate(() => document.activeElement?.textContent)) === "New draft",
        "New draft: Stay gives focus back",
    );
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.activeElement?.getAttribute("role") === "group");
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => document.activeElement?.textContent === "New draft");
    check(
        (await page.evaluate(() => document.activeElement?.textContent)) === "New draft",
        "New draft: Escape gives focus back",
    );
    // The search says how many players are left, once.
    const box = page.getByRole("searchbox", { name: "Search players" });
    const all = await page.locator(".otp-players li").count();
    await box.focus();
    await page.keyboard.type("zzzz");
    await page.waitForFunction(
        () => document.querySelector(".otp-sr")?.textContent === "No players",
    );
    check(true, "search: no match says 'No players'");
    await box.fill("");
    await page.keyboard.type("a");
    await page.waitForFunction(
        (n) => /^\d+ players?$/.test(document.querySelector(".otp-sr")?.textContent ?? "") && n > 0,
        all,
    );
    check(true, "search: a letter says how many players are left");
    check((await active(page)).startsWith("input"), "search: focus stays in the box");
    await page.close();
    // Setup: the arrow keys choose, one Tab stop for the group.
    const setup = await browser.newPage({ viewport: SIZES[0][1] });
    setup.setDefaultTimeout(WAIT);
    await setup.route("**/api/v1/practice/**", (route) => json(route, [], 200));
    await setup.goto(`${base}/practice/index.html`);
    const group = setup.getByRole("radiogroup", { name: "Who makes the picks" });
    await group.waitFor();
    const first = group.getByRole("radio").first();
    await first.focus();
    await setup.keyboard.press("ArrowRight");
    check(
        await group.getByRole("radio", { name: "I enter every pick" }).isChecked(),
        "setup: the right arrow chooses the next option",
    );
    await setup.keyboard.press("ArrowLeft");
    check(await first.isChecked(), "setup: the left arrow chooses the one before");
    const stops = await setup.evaluate(
        () =>
            [...document.querySelectorAll('input[name="otp-who"]')].filter(
                (el) =>
                    el.tabIndex >= 0 &&
                    (el.checked || !document.querySelector('input[name="otp-who"]:checked')),
            ).length,
    );
    check(stops === 1, "setup: the group is one Tab stop");
    await setup.close();
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
