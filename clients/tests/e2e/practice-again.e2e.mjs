// The end of a practice draft and the way to the next one, in a real Chromium (#1369): the
// draft board, "Finish for me" and Stop, the card at the end (also after a reload), "Draft
// again" from another spot, drafting with the advice hidden, "Try it differently" from a pick
// (#2109), and the past drafts.
//
//   npm run build:dashboard && node tests/e2e/practice-again.e2e.mjs [screenshot-dir]
//
// The server is a stand-in: a draft is over after one pick. Nothing here reaches the
// internet. The run is stopped after two minutes.
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { practicePlayers, practiceState } from "./league-fixture.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const axe = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const recording = readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8");
const shots = process.argv[2];
const WAIT = 20_000;
const TEAMS = 12;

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

/** What the channel says in draft `draftId`, and the report it sends when the draft is over. */
function channelOf(draftId, playoffs) {
    const messages = JSON.parse(recording.replaceAll('"d1"', JSON.stringify(draftId)));
    const report = messages.find((message) => message.type === "report");
    for (const team of report.report.teams) team.playoffs = playoffs;
    return { live: messages.filter((message) => message.type !== "report"), report };
}

/** The practice server: the drafts by id, each over after the person's one pick. */
function practiceServer(standIn, recorded) {
    const drafts = new Map();
    const picks = [];
    const starts = [];
    const pushes = [];
    const agains = [];
    const start = (slot) => {
        const n = drafts.size + 1;
        const draftId = `practice-${String(n).repeat(32)}`;
        const channel = channelOf(draftId, 0.4 + n / 10);
        // The recorded channel is seat 2's: whatever spot was asked for, the page plays there.
        const state = {
            ...practiceState(),
            draftId,
            slot: 2,
            managerId: "m2",
            teams: TEAMS,
            picksMade: 2,
            canUndo: false,
            entered: [],
            byHand: false,
            mine: [],
            clock: { ...practiceState().clock, pickNo: 3, round: 1, roundPick: 3, slot: 2 },
        };
        drafts.set(draftId, { state, channel, asked: slot });
        recorded.splice(0, recorded.length, ...channel.live);
        return state;
    };
    const pick = (draftId, playerId) => {
        const draft = drafts.get(draftId);
        const mine = [
            {
                pickNo: 3,
                round: 1,
                team: "You",
                isYou: true,
                name: "Chosen Player",
                position: "RB",
                playerId,
                nflTeam: "KC",
                price: null,
            },
        ];
        draft.state = { ...draft.state, mine, complete: true, yourTurn: false, clock: null };
        // From now on the channel has the report too, and it reaches the open page.
        recorded.push(draft.channel.report);
        pushes.push(setTimeout(() => standIn.push(draft.channel.report), 200));
        return draft.state;
    };
    const answer = (route) => {
        const request = route.request();
        const path = new URL(request.url()).pathname.replace(/^\/api\/v1\/practice\/?/, "");
        const body = request.postDataJSON() ?? {};
        const [draftId, action] = path.split("/");
        if (path === "") {
            starts.push(body);
            return json(route, start(body.slot ?? null), 201);
        }
        if (action === "again") {
            agains.push({ from: draftId, ...body });
            return json(route, start(null), 201);
        }
        if (action === "players") {
            const { players } = practicePlayers();
            const [first, ...rest] = players;
            const playerId = picks[0] ?? first.playerId;
            return json(route, { players: [{ ...first, playerId }, ...rest] });
        }
        if (action === "pick") {
            picks.push(body.playerId);
            return json(route, pick(draftId, body.playerId));
        }
        const draft = drafts.get(draftId);
        return draft === undefined
            ? json(route, { detail: "gone" }, 404)
            : json(route, draft.state);
    };
    return { answer, picks, starts, agains, stop: () => pushes.forEach(clearTimeout) };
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

const sideways = (page) =>
    page.evaluate(() => document.scrollingElement.scrollWidth > globalThis.innerWidth);

const button = (page, name) => page.getByRole("button", { name, exact: true });

async function boardAndFinish(page, practice, name) {
    await button(page, "Draft board").click();
    const seen = await page.evaluate(() => {
        const box = document.querySelector(".otp-grid-box").getBoundingClientRect();
        const mine = document.querySelector(".otp-board-grid thead [data-mine]");
        const at = mine.getBoundingClientRect();
        const row = document.querySelector(".otp-board-grid tbody tr");
        return {
            inView: at.left >= box.left && at.right <= box.right,
            first: row.querySelector("td").dataset.pos !== undefined,
            clock: document.querySelector(".otp-board-grid td[data-now]")?.dataset.mine === "",
        };
    });
    check(seen.inView, `${name}: the draft board shows the person's column`);
    check(seen.first, `${name}: the first pick is in the first cell`);
    check(seen.clock, `${name}: the box on the clock is the person's`);
    await button(page, "Players").click();
    // Stopped at once, nothing is picked: a pick would have gone out within half a second.
    await button(page, "Finish for me").click();
    await button(page, "Stop").click();
    await page.waitForTimeout(900);
    check(practice.picks.length === 0, `${name}: Stop stops Finish for me before a pick`);
    await button(page, "Finish for me").click();
    await page.locator(".otp-finish .otp-grade").waitFor();
    check(practice.picks.length === 1, `${name}: Finish for me ends the draft, with a grade`);
    const heading = await page.evaluate(() => document.activeElement?.textContent);
    check(heading === "Draft complete", `${name}: the keyboard is on the end's heading`);
    const said = await page.locator(".otp-finish").innerText();
    check(said.includes("50% playoff odds"), `${name}: the card has the odds`);
    check(said.includes("1 player was picked for you"), `${name}: the card says who picked`);
    const place = await page.locator(".otp-finish-place").innerText();
    check(/^\d+\w\w of \d+$/.test(place), `${name}: the place is said large`);
    const face = page.locator(".otp-finish-team li").first();
    check((await face.innerText()).includes("C. Player"), `${name}: the card shows the team`);
    // The spot's words grew when the grade came: "Draft again" is still beside it.
    const tops = await page
        .locator(".otp-again :is(select, button[type=submit])")
        .evaluateAll((all) => all.map((one) => Math.round(one.getBoundingClientRect().top)));
    check(Math.abs(tops[0] - tops[1]) < 4, `${name}: the spot and its button share a line`);
}

async function againOnYourOwn(page, practice, name) {
    await page.reload();
    await page.locator(".otp-finish .otp-grade").waitFor();
    check(true, `${name}: the card is still there after a reload`);
    await clean(page, `${name}, the end card`);
    await page.getByLabel("Draft spot").selectOption("9");
    await button(page, "Draft again").click();
    await page.locator(".otp-finish").waitFor({ state: "detached" });
    check(practice.starts.at(-1).slot === 9, `${name}: Draft again starts from the chosen spot`);
    // The advice hidden: not on the screen, not in the accessible page.
    await page.locator(".otp-advised button").waitFor();
    const advised = (await page.locator(".otp-advised button").innerText()).replace("Draft ", "");
    await button(page, "Hide advice").click();
    const words = await page.locator("#app").innerText();
    check(!words.includes(advised), `${name}: with the advice hidden the page doesn't name him`);
    const focus = await page.evaluate(() => document.activeElement?.id);
    check(focus === "otp-turn", `${name}: focus is on whose turn it is`);
    if (shots) await page.screenshot({ path: join(shots, `${name}-hidden.png`) });
    await page.locator(".otp-players button:not(.ot-tap, .otc-star)").first().click();
    await page.getByText("On your own, you and the advice agreed on 1 of 1 pick.").waitFor();
    const said = await page.locator(".otp-finish").innerText();
    check(said.includes("your best in 2 drafts"), `${name}: the card compares the two drafts`);
    if (shots) await page.screenshot({ path: join(shots, `${name}-end.png`) });
}

async function differently(page, practice, name) {
    const { width, height } = page.viewportSize();
    await page.getByText("Try it differently").click();
    await clean(page, `${name}, the picks to try again`);
    await page.setViewportSize({ width: 320, height: 640 });
    check(!(await sideways(page)), `${name}: the picks don't scroll sideways at 320 px`);
    await page.setViewportSize({ width, height });
    await page.getByRole("button", { name: /^Round 1 / }).click();
    await page.locator(".otp-finish").waitFor({ state: "detached" });
    check(practice.agains.at(-1).pickNo === 3, `${name}: a tap goes back to that pick`);
    await page.locator(".otp-players button:not(.ot-tap, .otc-star)").first().click();
    await page.locator(".otp-since").waitFor();
    const since = await page.locator(".otp-since").innerText();
    check(since.includes("From round 1:"), `${name}: the end sets it beside the draft it left`);
    check(since.includes("The other teams pick again too."), `${name}: and says why they differ`);
    await clean(page, `${name}, the comparison`);
    if (shots) await page.screenshot({ path: join(shots, `${name}-since.png`) });
}

async function pastDrafts(page, name) {
    // The row under "Draft again" leads to the league; back again, the same end.
    await page.locator(".otp-next").click();
    await page.waitForURL(/\/league\/$/);
    check(true, `${name}: the row after the draft lands on the League page`);
    await page.goBack();
    await page.locator(".otp-finish").waitFor();
    // "Practice", in the menu the finished draft has again, is the way to the form.
    await page.locator('.ots-pages [aria-current="page"]').click();
    const rows = page.locator(".otp-past-list > li");
    await rows.first().waitFor();
    check((await rows.count()) === 3, `${name}: all three drafts are in the list`);
    const newest = await rows.first().locator("summary").innerText();
    check(newest.includes("from round 1"), `${name}: the one that went back says from where`);
    await rows.first().locator("summary").focus();
    await page.keyboard.press("Enter");
    await rows.first().getByText("Chosen Player").waitFor();
    check(true, `${name}: a past draft opens by keyboard and shows the team`);
    await clean(page, `${name}, the past drafts`);
    // On a laptop the rounds, the past year and the past drafts stand beside the form, in that
    // order (#3236); on a phone the rounds are left out and the rest is under it.
    const at = await page.evaluate(() =>
        [".otp-setup", ".otp-spot", ".otp-next", ".otp-past"].map((part) => {
            const { left, right, top, bottom } = document
                .querySelector(`.otp-setup-wrap ${part}`)
                .getBoundingClientRect();
            return { left, right, top, bottom };
        }),
    );
    const [form, rounds, year, past] = at;
    const laptop = page.viewportSize().width >= 1000;
    check(
        laptop
            ? [rounds, year, past].every((one) => one.left > form.right && one.top < form.bottom) &&
                  rounds.bottom <= year.top &&
                  year.bottom <= past.top
            : rounds.right === rounds.left && form.bottom <= year.top && year.bottom <= past.top,
        `${name}: rounds, past year and past drafts ${laptop ? "beside" : "under"} the form`,
    );
    if (shots) await page.screenshot({ path: join(shots, `${name}-setup.png`), fullPage: true });
    await page.setViewportSize({ width: 320, height: 640 });
    check(!(await sideways(page)), `${name}: no sideways scroll at 320 px`);
    await button(page, "Clear the list").focus();
    await page.keyboard.press("Enter");
    await button(page, "Yes, clear them").waitFor();
    await page.keyboard.press("Enter");
    check((await rows.count()) === 3, `${name}: Clear the list asks first, a second Enter too`);
    await button(page, "Yes, clear them").focus();
    await page.keyboard.press("Enter");
    await rows.first().waitFor({ state: "detached" });
    const title = page.locator("h1:focus");
    check((await title.count()) === 1, `${name}: the keyboard is on the page's heading`);
    check(true, `${name}: then it is empty`);
}

async function play(browser, [width, height]) {
    const name = `${width} px`;
    const recorded = [];
    const standIn = standInServer(recorded, { staticDir: join(root, "dist/dashboard"), notes: [] });
    await new Promise((done) => standIn.server.listen(0, "127.0.0.1", done));
    const practice = practiceServer(standIn, recorded);
    // Less motion: colors change at once, so axe never measures one halfway.
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: "reduce" });
    try {
        page.setDefaultTimeout(WAIT);
        const errors = [];
        page.on("pageerror", (error) => errors.push(String(error)));
        await page.route(/\/api\/v1\/practice(\/|$)/, practice.answer);
        await page.goto(`http://127.0.0.1:${standIn.server.address().port}/practice/index.html`);
        await page.getByRole("button", { name: /^Start the/ }).click();
        await page.locator(".otp-advised button").waitFor();
        await boardAndFinish(page, practice, name);
        await againOnYourOwn(page, practice, name);
        await differently(page, practice, name);
        await pastDrafts(page, name);
        check(errors.length === 0, `${name}: no page errors ${errors.join("; ")}`);
    } finally {
        practice.stop();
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
    for (const size of [
        [390, 664],
        [1366, 768],
    ])
        await play(browser, size);
} finally {
    clearTimeout(watchdog);
    await browser.close();
}
