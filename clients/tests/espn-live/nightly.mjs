/* global fetch, AbortSignal */
// The nightly ESPN mock draft test (issue #309): the built extension in a real
// Chromium, in a live ESPN mock draft, against tonight's server code run on this
// machine. ESPN drafts for the computer teams; on our turns the test checks the panel,
// then presses ESPN's own DRAFT. Throughout it checks that every pick on ESPN's page
// reaches our board, quickly and as the same player, and at the end that our team
// matches ESPN's. When ESPN changes its page or its socket, this fails the next night
// instead of on someone's draft night. docs/ESPN_MOCK_TEST.md tells the whole story.
//
//   node tests/espn-live/nightly.mjs live        # ESPN_TEST_S2 + ESPN_TEST_SWID set
//   node tests/espn-live/nightly.mjs rehearsal   # a recorded mock on a stand-in ESPN
//
// Environment: OTC_OUT (folder for results and artifacts), OTC_BUNDLE (rehearsal:
// bundle.py's file), OTC_ESPN_BREAK (rehearsal: "selected" or "css", see standin.mjs),
// OTC_REHEARSAL_PICKS (rehearsal: stop after this many picks), OTC_CHROMIUM.
//
// It writes OTC_OUT/result.json ({result: ok|failed|skipped, problems, stats}) and
// OTC_OUT/problems.txt, and exits 0 whatever the draft did; the workflow reads the
// result. Every wait has a limit and the whole run is stopped at 24 minutes.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { panelOf } from "../e2e/panel.mjs";
import {
    compareBoards,
    lagReport,
    rosterProblems,
    roomsToTry,
    scrub,
    secretForms,
    signedOut,
    turnProblems,
    verdict,
} from "./checks.mjs";
import {
    disableAutopick,
    draftSuggested,
    enterLink,
    joinRoom,
    readLobby,
    readRoom,
} from "./espn-page.mjs";
import { installStandIn } from "./standin.mjs";

const MODE = process.argv[2];
if (MODE !== "live" && MODE !== "rehearsal") {
    console.error("usage: nightly.mjs live|rehearsal");
    process.exit(2);
}
const root = fileURLToPath(new URL("../..", import.meta.url));
const backend = join(root, "..", "backend");
const extension = join(root, "dist/extension");
const OUT = process.env.OTC_OUT ?? join(tmpdir(), "otc-espn-mock");
mkdirSync(OUT, { recursive: true });
const S2 = process.env.ESPN_TEST_S2?.trim() ?? "";
const SWID = process.env.ESPN_TEST_SWID?.trim() ?? "";
const TOKEN = randomBytes(24).toString("hex");
const SECRETS = [S2, SWID, TOKEN, SWID.replace(/[{}]/g, "")].flatMap(secretForms);
/** A live room seats real people: their team and display names are on ESPN's board
 * and in screenshots, and this repository's artifacts are public. So a live run keeps
 * only result.json and problems.txt (whose lines never quote a team); the pictures,
 * boards and page text are kept for rehearsals, whose teams are made up. */
const KEEP_DETAIL = MODE === "rehearsal";
const MINUTE = 60_000;
const HARD_LIMIT = 24 * MINUTE;
/** Lobby: rooms start every 5 minutes and let people in a minute or so before. */
const LOBBY_LIMIT = 11 * MINUTE;
/** Watching the draft: ESPN's computer teams take about 9 s a pick, so a 16-round
 * 8-team draft is about 20 minutes; this watches the first half or so. */
const WATCH_LIMIT = MODE === "live" ? 10 * MINUTE : 4 * MINUTE;
const PANEL_LIMIT = 60_000;
const TURN_LIMIT = 20_000;
const GRACE = 20_000;
const started = Date.now();
const log = (...words) =>
    console.log(
        scrub(`[${((Date.now() - started) / 1000).toFixed(0)}s] ${words.join(" ")}`, SECRETS),
    );

const found = { skipped: null, problems: [] };
const stats = { mode: MODE, picksSeen: 0, turns: 0 };
let server = null;
let context = null;

function finish() {
    const result = verdict(found);
    const body = { ...result, stats, at: new Date().toISOString() };
    writeFileSync(join(OUT, "result.json"), scrub(JSON.stringify(body, null, 2), SECRETS));
    writeFileSync(join(OUT, "problems.txt"), scrub(result.problems.join("\n"), SECRETS));
    log(result.summary);
    for (const problem of result.problems) log(`  ${problem}`);
    return result;
}

const watchdog = setTimeout(() => {
    found.problems.push(`Harness: still running after ${HARD_LIMIT / MINUTE} minutes; stopped.`);
    finish();
    server?.kill("SIGKILL");
    process.exit(0);
}, HARD_LIMIT);

function freePort() {
    return new Promise((resolve, reject) => {
        const probe = createServer();
        probe.once("error", reject);
        probe.listen(0, "127.0.0.1", () => {
            const { port } = probe.address();
            probe.close(() => resolve(port));
        });
    });
}

async function startServer() {
    const port = await freePort();
    const feeds = join(OUT, "feeds.txt");
    // The server's log can name a live room's teams: outside OTC_OUT on live runs.
    const serverLog = join(
        KEEP_DETAIL ? OUT : mkdtempSync(join(tmpdir(), "otc-espn-log-")),
        "server.log",
    );
    writeFileSync(serverLog, "");
    server = spawn(
        "uv",
        ["run", "--frozen", "python", "-m", "tests.espn_live.serve", String(port), feeds, MODE],
        {
            cwd: backend,
            env: { ...process.env, OTC_LIVE_TOKEN: TOKEN, ESPN_TEST_S2: "", ESPN_TEST_SWID: "" },
            stdio: ["ignore", "pipe", "pipe"],
        },
    );
    const lines = [];
    const keep = (chunk) => {
        lines.push(String(chunk));
        writeFileSync(serverLog, scrub(lines.join("").slice(-200_000), SECRETS));
    };
    server.stdout.on("data", keep);
    server.stderr.on("data", keep);
    const base = `http://127.0.0.1:${port}`;
    for (let i = 0; i < 240; i += 1) {
        if (server.exitCode !== null)
            throw new Error(`the server stopped: ${lines.join("").slice(-500)}`);
        try {
            if ((await fetch(`${base}/healthz`, { signal: AbortSignal.timeout(1000) })).ok)
                return { base, feeds };
        } catch {
            // not up yet
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
    }
    throw new Error("the server did not answer /healthz within 2 minutes");
}

/** Our board, as the server has it for the extension's latest feed (null: none yet). */
async function ourBoard(base, feeds) {
    const ids = existsSync(feeds) ? readFileSync(feeds, "utf8").split("\n").filter(Boolean) : [];
    const id = ids.at(-1);
    if (id === undefined) return null;
    try {
        const answer = await fetch(`${base}/api/v1/espn/feeds/${id}/live`, {
            headers: { authorization: `Bearer ${TOKEN}` },
            signal: AbortSignal.timeout(5000),
        });
        if (!answer.ok) return { feed: id, picks: [], status: answer.status };
        const live = await answer.json();
        return {
            feed: id,
            picks: live.snapshot.picks.map((p) => ({
                pickNo: p.pickNo,
                name: p.player.name,
                position: p.player.position,
                slot: p.draftSlot,
            })),
            status: 200,
        };
    } catch {
        return { feed: id, picks: [], status: 0 };
    }
}

async function configureExtension() {
    const worker =
        context.serviceWorkers()[0] ??
        (await context.waitForEvent("serviceworker", { timeout: 20_000 }));
    const extensionId = new URL(worker.url()).host;
    for (const page of context.pages()) if (page.url().includes(extensionId)) await page.close();
    const options = await context.newPage();
    await options.goto(`chrome-extension://${extensionId}/options.html`);
    await options.getByRole("button", { name: "Agree and continue" }).click();
    if (!(await options.locator("#advanced").evaluate((d) => d.open)))
        await options.click("#advanced summary");
    await options.fill("#serverUrl", `${serverBase}/`);
    await options.fill("#token", TOKEN);
    await options.click("#save");
    await options.locator("#result").getByText("Saved.").waitFor({ timeout: 20_000 });
    await options.close();
    log("extension set to the local server");
}

/** Live: find a snake room, join it, and return its draft room's address. */
async function enterLiveRoom(page) {
    await context.addCookies([
        {
            name: "espn_s2",
            value: S2,
            domain: ".espn.com",
            path: "/",
            secure: true,
            sameSite: "Lax",
        },
        {
            name: "SWID",
            value: SWID,
            domain: ".espn.com",
            path: "/",
            secure: true,
            sameSite: "Lax",
        },
    ]);
    const deadline = Date.now() + LOBBY_LIMIT;
    await page.goto("https://fantasy.espn.com/football/mockdraftlobby", {
        waitUntil: "domcontentloaded",
    });
    let rooms = [];
    for (let i = 0; i < 30 && rooms.length === 0; i += 1) {
        await page.waitForTimeout(1000);
        rooms = await readLobby(page);
    }
    stats.lobbyRooms = rooms.length;
    if (rooms.length === 0) {
        const text = await page.evaluate(() => document.body.innerText);
        if (/Mock Draft Lobby/i.test(text))
            found.skipped = "ESPN's mock draft lobby lists no rooms (off-season)";
        else
            found.problems.push(
                "Room: ESPN's mock draft lobby did not load or its layout changed (no rooms read).",
            );
        return null;
    }
    if (signedOut(rooms)) {
        found.problems.push(
            "Account: the test account is signed out (ESPN_TEST_S2 / ESPN_TEST_SWID expired?); see docs/ESPN_MOCK_TEST.md.",
        );
        return null;
    }
    const candidates = roomsToTry(rooms).slice(0, 3);
    if (candidates.length === 0) {
        found.skipped = `none of ESPN's ${rooms.length} mock rooms is a snake draft with a free seat`;
        return null;
    }
    for (const room of candidates) {
        log(`trying room "${room.name}" (${room.members}, ${room.time})`);
        await page.goto(new URL(room.link, "https://fantasy.espn.com").href, {
            waitUntil: "domcontentloaded",
        });
        await page.waitForTimeout(3000);
        if (!(await joinRoom(page))) {
            log("could not join; next room");
            continue;
        }
        stats.room = { name: room.name, leagueType: room.leagueType };
        while (Date.now() < deadline) {
            const link = await enterLink(page);
            if (link !== null) return link;
            await page.waitForTimeout(5000);
            if ((Date.now() - started) % (2 * MINUTE) < 5000)
                await page.reload({ waitUntil: "domcontentloaded" });
        }
        found.problems.push(
            `Room: joined "${room.name}" but its "Enter The Draft" link never appeared in ${LOBBY_LIMIT / MINUTE} minutes.`,
        );
        return null;
    }
    found.problems.push(
        "Room: could not join any of ESPN's mock rooms (the Join button may have changed).",
    );
    return null;
}

let serverBase = "";

async function watchDraft(page, panel, play) {
    const espnSeen = new Map();
    const oursSeen = new Map();
    const turns = [];
    const handled = new Set();
    let room = null;
    let ours = null;
    let screenshotTaken = false;
    let panelSeen = false;
    const begin = Date.now();
    const deadline = begin + WATCH_LIMIT;
    let playDone = false;
    if (play !== null) {
        play()
            .catch((error) => {
                found.problems.push(
                    `Harness: the stand-in ESPN failed: ${String(error).slice(0, 200)}`,
                );
            })
            .finally(() => {
                playDone = true;
            });
    }
    for (;;) {
        const now = Date.now();
        room = await readRoom(page).catch(() => room);
        if (room !== null) {
            for (const pick of room.picks)
                if (!espnSeen.has(pick.pickNo)) espnSeen.set(pick.pickNo, now);
        }
        ours = (await ourBoard(serverBase, feedsFile)) ?? ours;
        if (ours !== null)
            for (const pick of ours.picks)
                if (!oursSeen.has(pick.pickNo)) oursSeen.set(pick.pickNo, now);
        if (!panelSeen) panelSeen = (await page.locator("#ontheclock-overlay").count()) > 0;
        if (room?.autopick) await disableAutopick(page);
        if (room?.onClock?.mine && !handled.has(room.onClock.pickNo)) {
            const pickNo = room.onClock.pickNo;
            handled.add(pickNo);
            let said = "";
            let best = null;
            const until = Date.now() + TURN_LIMIT;
            while (Date.now() < until) {
                said = (await panel.query(".otc-clock-head").catch(() => null)) ?? "";
                best = await panel.query(".otc-best-name").catch(() => null);
                if (said.includes("You're on the clock") && best !== null) break;
                await page.waitForTimeout(250);
            }
            turns.push({ pickNo, said, best, seconds: (Date.now() - now) / 1000 });
            log(
                `our pick ${pickNo}: panel ${said.includes("You're on the clock") ? "said we're on the clock" : "did not say we're on the clock"}, ${best === null ? "no best pick" : "best pick shown"}`,
            );
            if (!screenshotTaken && KEEP_DETAIL) {
                await page
                    .screenshot({ path: join(OUT, "panel-on-the-clock.png") })
                    .catch(() => {});
                screenshotTaken = true;
            }
            await draftSuggested(page);
        }
        const done = room !== null && room.cells > 0 && room.picks.length >= room.cells;
        if (done || playDone || Date.now() > deadline) break;
        await page.waitForTimeout(1000);
    }
    // A last look, after giving our side time to catch up with ESPN's last picks.
    const end = Date.now() + GRACE;
    while (Date.now() < end) {
        ours = (await ourBoard(serverBase, feedsFile)) ?? ours;
        const now = Date.now();
        if (ours !== null)
            for (const pick of ours.picks)
                if (!oursSeen.has(pick.pickNo)) oursSeen.set(pick.pickNo, now);
        if (ours !== null && [...espnSeen.keys()].every((no) => oursSeen.has(no))) break;
        await page.waitForTimeout(1000);
    }
    room = await readRoom(page).catch(() => room);
    return { room, ours, espnSeen, oursSeen, turns, panelSeen, watchedMs: Date.now() - begin };
}

function judge(seen) {
    const { room, ours, espnSeen, oursSeen, turns, panelSeen, watchedMs } = seen;
    const espnPicks = room?.picks ?? [];
    stats.picksSeen = espnPicks.length;
    stats.turns = turns.length;
    stats.watchedSeconds = Math.round(watchedMs / 1000);
    if (KEEP_DETAIL)
        writeFileSync(
            join(OUT, "boards.json"),
            scrub(
                JSON.stringify({ espn: espnPicks, ours: ours?.picks ?? [], turns }, null, 2),
                SECRETS,
            ),
        );
    if (!panelSeen) found.problems.push("Panel: the panel never appeared on ESPN's draft page.");
    if (room === null || room.cells === 0) {
        found.problems.push(
            "Room: no draft board found on ESPN's draft page (its layout may have changed).",
        );
        return;
    }
    const unreadable = espnPicks.filter((p) => p.pickNo < 1 || p.name === "");
    if (espnPicks.length === 0 || unreadable.length > 0) {
        found.problems.push(
            espnPicks.length === 0
                ? `Room: ESPN's board showed no picks in ${Math.round(watchedMs / 1000)} s of drafting (its layout may have changed).`
                : `Room: ${unreadable.length} of ESPN's picks could not be read (player name or pick number missing: its layout may have changed).`,
        );
        return;
    }
    if (ours === null) {
        found.problems.push(
            "Server: the extension never started a feed: no line from ESPN's draft room reached our server.",
        );
        return;
    }
    found.problems.push(...compareBoards(espnPicks, ours.picks));
    const lag = lagReport(espnSeen, oursSeen, Date.now());
    stats.worstLagSeconds = Number(lag.worstSeconds.toFixed(1));
    stats.medianLagSeconds = Number(lag.medianSeconds.toFixed(1));
    found.problems.push(...lag.problems);
    const expected = new Set(
        espnPicks.filter((p) => p.column === room.ourColumn).map((p) => p.pickNo),
    ).size;
    found.problems.push(...turnProblems(turns, expected));
    if (room.ourColumn >= 0) {
        const espnRoster = espnPicks.filter((p) => p.column === room.ourColumn).map((p) => p.name);
        const ourRoster = ours.picks.filter(
            (p) => p.slot === room.ourColumn + 1 && espnSeen.has(p.pickNo),
        );
        if (espnRoster.length > 0) found.problems.push(...rosterProblems(espnRoster, ourRoster));
    } else {
        found.problems.push("Roster: could not tell which column of ESPN's board is our team.");
    }
}

/** What the page, the extension and the server said when the panel never came, in the log
 * of the run: this happened by chance in three of about 190 runs (22-25 December), and
 * nothing in their logs said why. Rehearsals only, as below. */
async function sayWhyNoPanel(page) {
    const notice = await page
        .locator("#ontheclock-espn-notice")
        .textContent({ timeout: 1000 })
        .catch(() => null);
    log(`no panel. The page's own notice: ${notice ?? "none"}`);
    for (const line of extensionSaid.slice(-10)) log(`  the page's console: ${line}`);
    const server = existsSync(join(OUT, "server.log"))
        ? readFileSync(join(OUT, "server.log"), "utf8").trimEnd().split("\n").slice(-15)
        : [];
    for (const line of server) log(`  the server: ${line}`);
}

/** The room's picture, ESPN's board HTML and the panel's text: for rehearsals only
 * (KEEP_DETAIL), as a live room shows real people's names. */
async function saveDetail(page, panelText) {
    await page.screenshot({ path: join(OUT, "room-at-end.png") }).catch(() => {});
    // A piece of ESPN's page to look at when its layout is what broke: the board.
    const boardHtml = await page
        .evaluate(() => {
            const board = document.querySelector(".draftBoardGrid__container, .draftBoardGrid");
            // Read (saved as text for a person to look at), never written into a page.
            // eslint-disable-next-line no-restricted-properties
            return board?.outerHTML ?? "";
        })
        .catch(() => "");
    writeFileSync(join(OUT, "espn-board.html.txt"), scrub(boardHtml.slice(0, 300_000), SECRETS));
    writeFileSync(join(OUT, "panel-at-end.txt"), scrub(panelText, SECRETS));
}

let feedsFile = "";
const extensionSaid = [];

async function main() {
    if (MODE === "live" && (S2 === "" || SWID === "")) {
        found.skipped =
            "no ESPN test account (secrets ESPN_TEST_S2 and ESPN_TEST_SWID are not set)";
        return;
    }
    if (!existsSync(join(extension, "manifest.json")))
        throw new Error("build the extension first (npm run build)");
    const started_ = await startServer();
    serverBase = started_.base;
    feedsFile = started_.feeds;
    log(`server up (${MODE})`);
    // The browser's profile stays out of OTC_OUT: the workflow uploads that folder.
    const profile = mkdtempSync(join(tmpdir(), "otc-espn-profile-"));
    context = await chromium.launchPersistentContext(profile, {
        channel: "chromium",
        headless: true,
        ...(process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 1600, height: 900 },
    });
    context.setDefaultTimeout(30_000);
    await configureExtension();
    const page = await context.newPage();
    page.on("dialog", (dialog) => void dialog.accept().catch(() => {}));
    page.on("console", (line) => extensionSaid.push(line.text().slice(0, 300)));
    const cdp = await context.newCDPSession(page);
    const panel = panelOf(page, cdp);
    let play = null;
    if (MODE === "live") {
        const link = await enterLiveRoom(page);
        if (link === null) return;
        log("entering the draft room");
        await page.goto(link, { waitUntil: "domcontentloaded" });
    } else {
        const bundle = JSON.parse(
            readFileSync(process.env.OTC_BUNDLE ?? join(OUT, "bundle.json"), "utf8"),
        );
        const standIn = await installStandIn(context, bundle, {
            breakage: process.env.OTC_ESPN_BREAK ?? "",
            log,
        });
        const limit = Number(process.env.OTC_REHEARSAL_PICKS ?? bundle.picks.length);
        await page.goto(standIn.url, { waitUntil: "domcontentloaded" });
        play = () => standIn.play(page, limit);
    }
    // The panel first: without it nothing else can be seen.
    const until = Date.now() + PANEL_LIMIT;
    while (Date.now() < until && (await page.locator("#ontheclock-overlay").count()) === 0)
        await page.waitForTimeout(500);
    const seen = await watchDraft(page, panel, play);
    const panelText = await panel.text().catch(() => "");
    if (KEEP_DETAIL) await saveDetail(page, panelText);
    if (KEEP_DETAIL && !seen.panelSeen) await sayWhyNoPanel(page);
    if (/server is busy|could not read this league|sign in first/i.test(panelText)) {
        found.problems.push(
            `Panel: it says "${panelText.match(/server is busy|could not read this league|sign in first/i)[0]}".`,
        );
    }
    judge(seen);
}

try {
    await main();
} catch (error) {
    found.problems.push(
        `Harness: ${scrub(String(error?.message ?? error), SECRETS)
            .split("\n")[0]
            .slice(0, 240)}`,
    );
} finally {
    finish();
    clearTimeout(watchdog);
    server?.kill("SIGTERM");
    await Promise.race([
        context?.close(),
        new Promise((resolve) => setTimeout(resolve, 10_000)),
    ]).catch(() => {});
    server?.kill("SIGKILL");
    process.exit(0);
}
