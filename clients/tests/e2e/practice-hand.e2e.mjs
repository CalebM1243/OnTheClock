// A draft entered by hand (the backup for a draft room the page can't read), in a real
// Chromium against a stand-in server: one pick is only typing and Enter at 1280 px, by
// touch at 390 px, a wrong pick is one press from undone, and when the server forgets
// the draft (a restart at pick 60) one press starts it again from the picks the browser
// kept. Checked as in a11y.e2e.mjs: WCAG 2.1 AA, target sizes and the screen's width.
//
//   npm run build:dashboard && node tests/e2e/practice-hand.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const DESKTOP_1280 = { viewport: { width: 1280, height: 800 } };
const DRAFT = `practice-${"ab".repeat(16)}`;
const TEAMS = 12;
const ROUNDS = 15;
const ME = 7;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const EVERYONE = Array.from({ length: 200 }, (_, i) => ({
    playerId: String(1000 + i),
    name: `Player ${String(i + 1).padStart(3, "0")}`,
    position: ["QB", "RB", "WR", "TE"][i % 4],
    nflTeam: "KC",
    adp: Math.round((i + 1) * 10) / 10,
}));

/** The slot on the clock at `pickNo` of a snake draft. */
function slotAt(pickNo) {
    const round = Math.ceil(pickNo / TEAMS);
    const within = ((pickNo - 1) % TEAMS) + 1;
    return round % 2 === 1 ? within : TEAMS + 1 - within;
}

/** A stand-in for the practice routes of a draft entered by hand. */
function standIn() {
    const server = { picks: [], alive: true, posts: [], hasDraft: false };
    const state = () => {
        const done = server.picks.length === TEAMS * ROUNDS;
        const pickNo = server.picks.length + 1;
        const slot = slotAt(pickNo);
        const row = (id, n) => ({
            pickNo: n,
            round: Math.ceil(n / TEAMS),
            team: slotAt(n) === ME ? "You" : `Team ${slotAt(n)}`,
            isYou: slotAt(n) === ME,
            name: EVERYONE.find((p) => p.playerId === id)?.name ?? "Someone not on the list",
            position: EVERYONE.find((p) => p.playerId === id)?.position ?? null,
            price: null,
        });
        const rows = server.picks.map((id, i) => row(id, i + 1));
        return {
            draftId: DRAFT,
            slot: ME,
            managerId: `m${ME}`,
            teams: TEAMS,
            rounds: ROUNDS,
            picksMade: server.picks.length,
            totalPicks: TEAMS * ROUNDS,
            complete: done,
            yourTurn: !done && slot === ME,
            clock: done
                ? null
                : {
                      pickNo,
                      round: Math.ceil(pickNo / TEAMS),
                      roundPick: ((pickNo - 1) % TEAMS) + 1,
                      slot,
                      managerId: `m${slot}`,
                  },
            clockTeam: done ? null : slot === ME ? "You" : `Team ${slot}`,
            recent: rows.slice(-12),
            mine: rows.filter((r) => r.isYou),
            leaguemates: [],
            notes: ["You enter every team's pick; the panel follows the board you make."],
            auction: null,
            byHand: true,
            entered: [...server.picks],
            canUndo: server.picks.length > 0 && !done,
        };
    };
    const answer = async (route) => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        const body = request.postData() ? JSON.parse(request.postData()) : {};
        if (request.method() === "POST" && path === "/api/v1/practice") {
            server.posts.push(body);
            server.picks = body.picks ?? [];
            server.hasDraft = true;
            return json(route, state(), 201);
        }
        if (!server.hasDraft) return json(route, { detail: "gone" }, 404);
        if (path.endsWith("/players")) {
            const q = (new URL(request.url()).searchParams.get("q") ?? "").toLowerCase();
            const taken = new Set(server.picks);
            const found = EVERYONE.filter(
                (p) => !taken.has(p.playerId) && p.name.toLowerCase().includes(q),
            );
            return json(route, { players: found.slice(0, 60) });
        }
        if (path.endsWith("/entry")) {
            const taken = new Set(server.picks);
            const from = server.picks.length + 1;
            return json(route, {
                players: EVERYONE.map((p) => ({ ...p, taken: taken.has(p.playerId) })),
                open: Array.from({ length: TEAMS * ROUNDS - from + 1 }, (_, i) => ({
                    pickNo: from + i,
                    round: Math.ceil((from + i) / TEAMS),
                    roundPick: ((from + i - 1) % TEAMS) + 1,
                    team: slotAt(from + i) === ME ? "You" : `Team ${slotAt(from + i)}`,
                    isYou: slotAt(from + i) === ME,
                })),
            });
        }
        if (path.endsWith("/picks")) {
            server.picks.push(...body.playerIds);
            return json(route, state());
        }
        if (path.endsWith("/pick")) {
            if (server.picks.includes(body.playerId))
                return json(route, { detail: "that player is already taken" }, 409);
            server.picks.push(body.playerId);
            return json(route, state());
        }
        if (path.endsWith("/undo")) {
            server.picks.splice(-(body.count ?? 1));
            return json(route, state());
        }
        return json(route, state());
    };
    return { server, answer };
}

async function newPage(browser, settings, standin) {
    const page = await browser.newPage(settings);
    page.setDefaultTimeout(WAIT);
    const errors = [];
    page.on("pageerror", (error) => errors.push(`page error: ${error.message}`));
    await page.route("**/api/v1/practice**", standin.answer);
    await page.route("**/api/v1/practice/**", standin.answer);
    return { page, errors };
}

/** Signed in, with `setup` as "Your league" (none: a first visit). */
async function remember(page, base, setup) {
    await page.goto(`${base}/practice/`);
    await page.evaluate(() =>
        globalThis.localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        ),
    );
    if (setup === null) return;
    await page.evaluate(
        (kept) => globalThis.localStorage.setItem("ontheclock.setup.v1", JSON.stringify(kept)),
        setup,
    );
}

async function start(page, base) {
    // The draft spot "Your league" holds (set on any Prep page) is chosen when it opens.
    await remember(page, base, { slot: ME });
    await page.reload();
    await page.getByRole("radio", { name: "I enter every pick" }).click();
    await page.getByRole("button", { name: "Start the practice draft" }).click();
    await page.getByRole("region", { name: "Enter the picks" }).waitFor();
}

const pickLine = (page) => page.getByTestId("pick-line").innerText();

/** Sixty picks pasted, checked and added, and taken back, with one name to say. */
async function paste(browser, base, settings, width) {
    const standin = standIn();
    const { page, errors } = await newPage(browser, settings, standin);
    await start(page, base);
    const lines = EVERYONE.slice(0, 60).map(
        (p, i) =>
            `${Math.floor(i / TEAMS) + 1}.${String((i % TEAMS) + 1).padStart(2, "0")} ${p.name}, ${p.position}, ${p.nflTeam}`,
    );
    lines[30] = "3.07 Somebody Unheard, RB";
    const began = Date.now();
    await page.getByText("Paste picks").click();
    await page.getByLabel("The picks so far, one a line").fill(["Round 1", ...lines].join("\n"));
    await page.getByRole("button", { name: "Check them" }).click();
    await page.getByRole("button", { name: "Not on the list" }).click();
    const askingProblems = await pageProblems(page, null, settings);
    await page.getByRole("button", { name: "Add 60 picks" }).click();
    await page.getByText("pick 61 of 180").first().waitFor();
    check(Date.now() - began < 60_000, `60 picks are in within a minute at ${width} px`);
    await page.getByRole("button", { name: "Take back the 60 picks you pasted" }).click();
    await page.getByText("pick 1 of 180").first().waitFor();
    check(standin.server.picks.length === 0, "one press takes the paste back");
    const problems = [...errors, ...askingProblems];
    check(problems.length === 0, `the paste at ${width} px is clean: ${problems.join("; ")}`);
    await page.close();
}

async function main() {
    check(existsSync(join(root, "dist/dashboard/index.html")), "the dashboard has been built");
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        // 1280 px: only typing and Enter, 60 picks, then a wrong pick undone.
        const desk = standIn();
        const { page, errors } = await newPage(browser, DESKTOP_1280, desk);
        await start(page, base);
        check(
            (await pickLine(page)).includes("1.01, Team 1"),
            "the page says whose pick it is as round.pick and team",
        );
        check(
            desk.server.posts[0].mode === "byHand" && desk.server.posts[0].slot === ME,
            "the draft is started by hand with the person's own draft spot",
        );
        const box = page.getByLabel("Player picked");
        check(await box.evaluate((el) => el === document.activeElement), "the box has focus");
        await page.keyboard.type("001");
        await page.getByText("Enter takes Player 001 (QB, KC)").waitFor();
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => /1\.02, Team 2/.test(document.body.innerText));
        for (let n = 2; n <= 60; n++) {
            // Not one click: the box is ready again after each pick.
            await page.keyboard.type(String(n).padStart(3, "0"));
            await page.keyboard.press("Enter");
            await page.waitForFunction(
                (count) => document.body.innerText.includes(`pick ${count + 1} of 180`),
                n,
            );
        }
        check(desk.server.picks.length === 60, "60 picks entered with only typing and Enter");
        check(
            (await pickLine(page)).includes("6.01, Team 12"),
            "the line follows the snake order: round 6 starts with team 12",
        );
        // A wrong pick, then undo, then the right one.
        await page.keyboard.type("061");
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => document.body.innerText.includes("pick 62 of 180"));
        await page.getByRole("button", { name: "Undo Player 061" }).click();
        await page.waitForFunction(() => document.body.innerText.includes("pick 61 of 180"));
        check(desk.server.picks.length === 60, "undo takes the last pick back");
        await page.keyboard.type("062");
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => document.body.innerText.includes("pick 62 of 180"));
        check(desk.server.picks.at(-1) === "1061", "the right player was entered after the undo");
        // The server restarts and forgets the draft.
        const before = [...desk.server.picks];
        // The browser's copy is saved just after the page shows a pick: a reload in between
        // is faster than a person, and finds 60 picks.
        await page.waitForFunction(() => {
            const kept = globalThis.localStorage.getItem("ontheclock.practice.hand.v1");
            return kept && JSON.parse(kept).entered.length === 61;
        });
        desk.server.hasDraft = false;
        await page.reload();
        await page.getByRole("button", { name: "Start again from your 61 picks" }).click();
        await page.getByRole("region", { name: "Enter the picks" }).waitFor();
        check(
            JSON.stringify(desk.server.picks) === JSON.stringify(before) &&
                desk.server.posts.at(-1).picks.length === 61,
            "one press rebuilds the draft from the browser's 61 picks, in one request",
        );
        check(
            (await pickLine(page)).includes("pick 62 of 180"),
            "the board is where it was before the restart",
        );
        const desktopProblems = [...errors, ...(await pageProblems(page, null, DESKTOP_1280))];
        check(desktopProblems.length === 0, `1280 px page is clean: ${desktopProblems.join("; ")}`);
        await page.close();

        // 390 px: from "Enter picks by hand" to a running board in two taps (#3096).
        const quick = standIn();
        const two = await newPage(browser, PHONE, quick);
        await remember(two.page, base, null);
        await two.page.goto("about:blank");
        await two.page.goto(`${base}/practice/#by-hand`);
        await two.page.getByRole("button", { name: "Choose your draft spot" }).waitFor();
        const spots = two.page.getByRole("radiogroup", { name: "Draft spot" });
        const [form, first, fifth] = await Promise.all([
            two.page.locator(".otp-setup").boundingBox(),
            spots.locator("label").nth(0).boundingBox(),
            spots.locator("label").nth(4).boundingBox(),
        ]);
        const spare = form.width - (fifth.x + fifth.width - first.x);
        check(Math.abs(spare) < 2, `the spots fill the form's width: ${spare} px left`);
        const askingProblems = await pageProblems(two.page, null, PHONE);
        check(
            askingProblems.length === 0,
            `the asking page is clean: ${askingProblems.join("; ")}`,
        );
        await spots.getByRole("radio", { name: "Spot 7", exact: true }).tap();
        await two.page.getByRole("button", { name: "Start the practice draft" }).tap();
        await two.page.getByRole("region", { name: "Enter the picks" }).waitFor();
        check(quick.server.posts[0].slot === 7, "the board runs from the tapped spot");
        const saved = await two.page.evaluate(() =>
            JSON.parse(globalThis.localStorage.getItem("ontheclock.setup.v1")),
        );
        check(saved.slot === 7, "the tapped spot is saved with the settings");
        check(two.errors.length === 0, `two taps, no errors: ${two.errors.join("; ")}`);
        await two.page.close();

        // 390 px, by touch.
        const phoneStandIn = standIn();
        const phone = await newPage(browser, PHONE, phoneStandIn);
        await start(phone.page, base);
        await phone.page.getByRole("button", { name: "Take Player 003" }).tap();
        await phone.page.waitForFunction(() => document.body.innerText.includes("pick 2 of 180"));
        check(phoneStandIn.server.picks[0] === "1002", "a tap on a player enters the pick");
        await phone.page.getByRole("button", { name: "Undo Player 003" }).tap();
        await phone.page.waitForFunction(() => document.body.innerText.includes("pick 1 of 180"));
        check(phoneStandIn.server.picks.length === 0, "a tap on Undo takes it back");
        const phoneProblems = [...phone.errors, ...(await pageProblems(phone.page, null, PHONE))];
        check(phoneProblems.length === 0, `390 px page is clean: ${phoneProblems.join("; ")}`);
        await paste(browser, base, DESKTOP_1280, 1280);
        await paste(browser, base, PHONE, 390);
        await phone.page.close();
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error.message);
        process.exit(1);
    });
