// A short practice draft with a 30 second pick clock, in a real Chromium and in real time
// (#3120): the other teams one at a time, Skip, Pause, the time running out, the end's line,
// and the clock still there in "Draft again". Also: nothing moves when the turn comes, axe
// finds nothing, and no sideways scroll at 320 px.
//
//   npm run build:dashboard && node tests/e2e/practice-clock.e2e.mjs [screenshot-dir]
//
// The server is a stand-in with four teams and three rounds, and makes the other teams' picks
// at once, as the real one does. Phone and laptop run side by side; stopped after two minutes.
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const axe = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const recording = readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8");
const shots = process.argv[2];
const [TEAMS, ROUNDS, SLOT] = [4, 3, 2];
const TOTAL = TEAMS * ROUNDS;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const slotAt = (n) => {
    const [at, round] = [(n - 1) % TEAMS, Math.ceil(n / TEAMS)];
    return round % 2 === 1 ? at + 1 : TEAMS - at;
};
const NAMES = ["Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Gum", "Hazel", "Ivy", "Juniper"];
const POOL = Array.from({ length: 40 }, (_, i) => ({
    playerId: String(500 + i),
    name: `${NAMES[i % 10]} Player ${i + 1}`,
    position: ["RB", "WR", "WR", "TE"][i % 4],
    nflTeam: "KC",
    adp: i + 1,
}));

/** The practice server; `picks` are the person's own requests. */
function practiceServer() {
    let drafts = 0;
    let made = [];
    const picks = [];
    const left = () => POOL.filter((p) => !made.includes(p));
    const run = () => {
        while (made.length < TOTAL && slotAt(made.length + 1) !== SLOT) made.push(left()[0]);
    };
    const state = () => {
        const all = made.map((player, i) => {
            const slot = slotAt(i + 1);
            return {
                ...player,
                pickNo: i + 1,
                round: Math.ceil((i + 1) / TEAMS),
                team: slot === SLOT ? "You" : `Team ${slot}`,
                isYou: slot === SLOT,
                kept: false,
                price: null,
            };
        });
        const n = made.length + 1;
        const complete = n > TOTAL;
        const round = Math.ceil(n / TEAMS);
        const roundPick = n - (round - 1) * TEAMS;
        const mine = all.filter((p) => p.isYou);
        return {
            draftId: `practice-${String(drafts).repeat(32)}`,
            slot: SLOT,
            managerId: "m2",
            teams: TEAMS,
            rounds: ROUNDS,
            picksMade: made.length,
            totalPicks: TOTAL,
            complete,
            yourTurn: !complete,
            clock: complete ? null : { pickNo: n, round, roundPick, slot: SLOT, managerId: "m2" },
            clockTeam: complete ? null : "You",
            recent: all.slice(-12),
            mine,
            leaguemates: [1, 2, 3, 4].map((slot) => ({ slot, name: `Team ${slot}` })),
            notes: [],
            auction: null,
            byHand: false,
            entered: [],
            canUndo: !complete && mine.length > 0,
        };
    };
    const answer = (route) => {
        const request = route.request();
        const json = (body, status = 200) =>
            route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
        const path = new URL(request.url()).pathname.split("/").at(-1);
        const body = request.postDataJSON() ?? {};
        if (path === "practice") {
            drafts += 1;
            made = [];
            run();
            return json(state(), 201);
        }
        if (path === "players") return json({ players: left(), picksFrom: "sleeper" });
        if (path === "pick") {
            if (body.pickNo !== made.length + 1) return json({ detail: "made already" }, 409);
            picks.push(body.playerId);
            made.push(POOL.find((p) => p.playerId === body.playerId));
            run();
        }
        return json(state());
    };
    return { answer, picks };
}

async function clean(page, what) {
    await page.evaluate(axe);
    for (const colorScheme of ["dark", "light"]) {
        await page.emulateMedia({ colorScheme });
        const found = await page.evaluate(async () => {
            const tags = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"];
            const { violations } = await globalThis.axe.run(document, { runOnly: tags });
            return violations.map((v) => `${v.id} at ${v.nodes.map((n) => n.target).join(", ")}`);
        });
        check(found.length === 0, `${what}, ${colorScheme}: axe finds nothing ${found.join("; ")}`);
    }
}

const button = (page, name) => page.getByRole("button", { name, exact: true });
/** Where the strip ends and the list of players begins. */
const places = (page) =>
    page.evaluate(() => {
        const at = (what) => document.querySelector(what).getBoundingClientRect();
        return [
            at(".otp-clock").bottom,
            at(".otp-board .otp-filters").top + globalThis.scrollY,
        ].map(Math.round);
    });
async function narrow(page, name) {
    const size = page.viewportSize();
    await page.setViewportSize({ width: 320, height: 640 });
    const wide = await page.evaluate(
        () => document.scrollingElement.scrollWidth > globalThis.innerWidth,
    );
    check(!wide, `${name}: no sideways scroll at 320 px`);
    await page.setViewportSize(size);
}
const shot = async (page, name) => {
    if (shots) await page.screenshot({ path: join(shots, `${name}.png`) });
};

async function play(browser, [width, height]) {
    const name = `${width} px`;
    const recorded = JSON.parse(recording.replaceAll('"d1"', `"practice-${"1".repeat(32)}"`));
    const standIn = standInServer(recorded, { staticDir: join(root, "dist/dashboard"), notes: [] });
    await new Promise((done) => standIn.server.listen(0, "127.0.0.1", done));
    const server = practiceServer();
    // Less motion: colors change at once, so axe never measures one halfway.
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: "reduce" });
    try {
        page.setDefaultTimeout(20_000);
        const errors = [];
        page.on("pageerror", (error) => errors.push(String(error)));
        await page.route(/\/api\/v1\/practice(\/|$)/, server.answer);
        await page.goto(`http://127.0.0.1:${standIn.server.address().port}/practice/index.html`);
        await page.getByLabel("Pick clock").selectOption("30");
        const others = await page.getByLabel("Other teams pick").inputValue();
        check(others === "one", `${name}: a clock sets the other teams to one at a time`);
        await page.getByRole("button", { name: /^Start the/ }).click();
        const strip = page.locator(".otp-clock");
        await strip.getByText("Team 1 is picking").waitFor();
        await button(page, "Pause").click();
        await clean(page, `${name}, the others picking`);
        await narrow(page, `${name}, the others picking`);
        await shot(page, `${width}-others`);
        const before = await places(page);
        await button(page, "Skip to my turn").click();
        await strip.getByText("You're on the clock").waitFor();
        const started = Date.now();
        const after = await places(page);
        check(
            String(before) === String(after),
            `${name}: nothing moves when the turn comes (${before}; ${after})`,
        );
        const bar = await page.locator(".otp-clock-bar").isVisible();
        check(!bar, `${name}: with less motion only the number counts`);
        await narrow(page, `${name}, the turn`);
        await page.locator('.otp-clock[data-low="true"]').waitFor({ timeout: 30_000 });
        await clean(page, `${name}, the last seconds`);
        await shot(page, `${width}-last-seconds`);
        await page.getByText("Time ran out: Birch Player 2 was taken for you.").last().waitFor();
        const took = Math.round((Date.now() - started) / 1000);
        check(took >= 29 && took <= 33, `${name}: the time ran out after ${took} seconds`);
        check(server.picks.length === 1, `${name}: one pick was made`);
        for (const n of [2, 3]) {
            await button(page, "Skip to my turn").click();
            await page
                .locator(".otp-players button:not(.ot-tap, .otc-star):enabled")
                .first()
                .click();
            check(true, `${name}: pick ${n} is the person's own`);
        }
        await page.getByText("Skip to the end").waitFor();
        await page.locator(".otp-finish").waitFor();
        const line = page.getByText(/^You used \d+ seconds? a pick on average, 30 at most\./);
        check((await line.innerText()).endsWith("in round 1."), `${name}: the end says the time`);
        await shot(page, `${width}-end`);
        await button(page, "Draft again").click();
        await strip.getByText("Team 1 is picking").waitFor();
        check(true, `${name}: Draft again has the clock again`);
        check(errors.length === 0, `${name}: no page errors ${errors.join("; ")}`);
    } finally {
        await page.close();
        standIn.server.close();
    }
}

const executablePath = process.env.OTC_CHROMIUM;
const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
});
if (shots) mkdirSync(shots, { recursive: true });
try {
    await Promise.all([play(browser, [390, 844]), play(browser, [1440, 900])]);
} finally {
    clearTimeout(watchdog);
    await browser.close();
}
