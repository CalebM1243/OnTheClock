/* global window */
// The Sleeper mock draft rehearsal (the Sleeper twin of ../espn-live/nightly.mjs): the
// built extension in a real Chromium, on a stand-in Sleeper draft page playing a real
// recorded draft, against this commit's server run on this machine. It checks that
// every pick Sleeper makes reaches our board quickly and as the same player, that the
// panel says when it is our turn and gives advice, that the extension (not the server)
// reads Sleeper and feeds the server (PR 267), that the extension's page tap hears the
// draft page's socket, and in an auction that the panel names the player on the block
// with bid advice. docs/SLEEPER_MOCK_TEST.md tells the whole story.
//
//   node tests/sleeper-live/rehearsal.mjs snake
//   node tests/sleeper-live/rehearsal.mjs auction
//
// Environment: OTC_BUNDLE (backend/tests/sleeper_live/bundle.py's file), OTC_OUT (folder
// for results and artifacts), OTC_SLEEPER_BREAK ("api" or "socket", see standin.mjs, or
// "feed": the extension's feed to our server is blocked),
// OTC_REHEARSAL_PICKS (stop after this many picks), OTC_CHROMIUM.
//
// It writes OTC_OUT/result.json ({result: ok|failed, problems, stats}) and
// OTC_OUT/problems.txt, and exits 0 whatever the draft did; the workflow reads the
// result. Every wait has a limit and the whole run is stopped at 12 minutes.
import { randomBytes } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Lets the browser's routes see the extension worker's own requests (Sleeper's API).
process.env.PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS = "1";
const { chromium } = await import("playwright-core");
const { panelOf } = await import("../e2e/panel.mjs");
const { compareBoards, lagReport, namesMatch, scrub, turnProblems, verdict } =
    await import("../espn-live/checks.mjs");
const { SLEEPER_LAG_LIMIT_SECONDS, blockProblems, feedProblems, priceProblems, socketProblems } =
    await import("./checks.mjs");
const { standInSleeper } = await import("./standin.mjs");
const { configureExtension, launchBrowser, ourBoard, startServer } = await import("./harness.mjs");

const KIND = process.argv[2];
if (KIND !== "snake" && KIND !== "auction") {
    console.error("usage: rehearsal.mjs snake|auction");
    process.exit(2);
}
const OUT = process.env.OTC_OUT ?? join(tmpdir(), `otc-sleeper-${KIND}`);
mkdirSync(OUT, { recursive: true });
const BREAKAGE = process.env.OTC_SLEEPER_BREAK ?? "";
const TOKEN = randomBytes(24).toString("hex");
const SECRETS = [TOKEN];
const MINUTE = 60_000;
const HARD_LIMIT = 12 * MINUTE;
const PANEL_LIMIT = 60_000;
const TURN_LIMIT = 20_000;
const GRACE = 20_000;
/** The computer's picks: Sleeper's take about 10 s in a mock with a 10 s timer; the
 * rehearsal goes faster, but slower than the 250 ms that would merge two hints. */
const GAP_MS = 700;
/** One auction lot, nomination to sale (the high bid comes halfway). */
const LOT_MS = 2400;
/** The block card's name for a player the advice has no row for (Panel.tsx). */
const NOT_ON_SHEET = "A player not on our list";
const started = Date.now();
const log = (...words) =>
    console.log(
        scrub(`[${((Date.now() - started) / 1000).toFixed(0)}s] ${words.join(" ")}`, SECRETS),
    );

const found = { skipped: null, problems: [] };
const stats = { kind: KIND, breakage: BREAKAGE || null };
let server = null;
let context = null;
let standIn = null;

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

/** In the page's own world, before anything else runs: count what the extension's
 * page tap passes on (pick hints, and the players it says are on the block). */
function countTap() {
    window.__otcHeard = { hints: 0, blocks: [] };
    window.addEventListener("message", (event) => {
        const data = event.data;
        if (data?.kind === "ontheclock-sleeper-pick-seen") window.__otcHeard.hints += 1;
        const id = data?.kind === "ontheclock-sleeper-block" ? data.news?.block?.playerId : null;
        if (typeof id === "string" && !window.__otcHeard.blocks.includes(id))
            window.__otcHeard.blocks.push(id);
    });
}

/** Choose our team on the panel, if it asks. */
async function chooseTeam(panel, slot) {
    const until = Date.now() + PANEL_LIMIT;
    while (Date.now() < until) {
        const text = await panel.text().catch(() => "");
        if (text.includes("Which team is yours?")) {
            await panel.click(".otc-picker button", { index: slot - 1 });
            log(`chose team ${slot} on the panel`);
            return true;
        }
        if (
            /You're on the clock|You're up|is picking|Draft hasn't started|you can bid on one player/.test(
                text,
            )
        )
            return true;
        await new Promise((resolve) => setTimeout(resolve, 250));
    }
    found.problems.push("Panel: the panel never offered the draft's teams to choose ours from.");
    return false;
}

async function main() {
    const bundle = JSON.parse(
        readFileSync(process.env.OTC_BUNDLE ?? join(OUT, "bundle.json"), "utf8"),
    );
    const spec = bundle[KIND];
    standIn = await standInSleeper(spec, { breakage: BREAKAGE, log });
    const started_ = await startServer({
        sleeper: standIn.base,
        token: TOKEN,
        logFile: join(OUT, "server.log"),
        secrets: SECRETS,
    });
    server = started_.child;
    const serverBase = started_.base;
    log(`server up; stand-in Sleeper playing the recorded ${KIND}`);
    context = await launchBrowser(chromium);
    await standIn.install(context);
    await configureExtension(context, serverBase, TOKEN);
    log("extension set to the local server");
    if (BREAKAGE === "feed") {
        // The extension's feed never reaches our server (as if PR 267's route broke):
        // the server must read Sleeper itself, and the Feed check must say so.
        await context.route(`${serverBase}/api/v1/sleeper/drafts/*/feed`, (route) => route.abort());
    }
    const page = await context.newPage();
    await page.addInitScript(countTap);
    page.on("dialog", (dialog) => void dialog.accept().catch(() => {}));
    const cdp = await context.newCDPSession(page);
    const panel = panelOf(page, cdp);
    await page.goto(standIn.url, { waitUntil: "domcontentloaded" });
    const until = Date.now() + PANEL_LIMIT;
    while (Date.now() < until && (await page.locator("#ontheclock-overlay").count()) === 0)
        await page.waitForTimeout(250);
    if ((await page.locator("#ontheclock-overlay").count()) === 0) {
        found.problems.push("Panel: the panel never appeared on Sleeper's draft page.");
        return;
    }
    if (!(await chooseTeam(panel, spec.mySlot))) return;

    const limit = Number(process.env.OTC_REHEARSAL_PICKS ?? spec.picks.length);
    const oursSeen = new Map();
    const turns = [];
    const lots = [];
    let ours = null;
    let playing = true;
    const begin = Date.now();

    /** Our turn: the panel must say so and offer advice. */
    async function ourTurn(pickNo) {
        const from = Date.now();
        let said = "";
        let best = null;
        while (Date.now() - from < TURN_LIMIT) {
            if (standIn.auction) {
                said = (await panel.query('[aria-label="Your budget"]').catch(() => null)) ?? "";
                best = said === "" ? null : said;
                if (best !== null) {
                    said = "You're on the clock"; // our nomination: the sheet is the advice
                    break;
                }
            } else {
                said = (await panel.query(".otc-clock-head").catch(() => null)) ?? "";
                best = await panel.query(".otc-best-name").catch(() => null);
                if (said.includes("You're on the clock") && best !== null) break;
            }
            await page.waitForTimeout(200);
        }
        turns.push({ pickNo, said, best, seconds: (Date.now() - from) / 1000 });
        if (turns.length === 1)
            await page.screenshot({ path: join(OUT, "panel-on-our-turn.png") }).catch(() => {});
    }

    /** Follow our board on the server, and in an auction the panel's block card. */
    async function watch() {
        // Let the extension start the draft's feed before our own asking starts the
        // server's (otherwise the server would read Sleeper itself from the start).
        for (let i = 0; i < 80 && standIn.reads.browser.picks === 0; i += 1)
            await page.waitForTimeout(250);
        let lastBlockCheck = 0;
        while (playing) {
            const now = Date.now();
            ours = (await ourBoard(serverBase, standIn.draftId, TOKEN)) ?? ours;
            if (ours !== null)
                for (const pick of ours.picks)
                    if (!oursSeen.has(pick.pickNo)) oursSeen.set(pick.pickNo, Date.now());
            if (standIn.auction && now - lastBlockCheck >= 150) {
                lastBlockCheck = now;
                const lot = standIn.nominations.at(-1);
                if (lot !== undefined) {
                    let entry = lots.find((l) => l.pickNo === lot.pickNo);
                    if (entry === undefined) {
                        entry = {
                            pickNo: lot.pickNo,
                            name: lot.name,
                            seconds: null,
                            verdict: "",
                            shown: "",
                            unnamed: false,
                        };
                        lots.push(entry);
                    }
                    if (entry.seconds === null) {
                        const name = await panel
                            .query(".otc-block .otc-best-name")
                            .catch(() => null);
                        entry.shown = name ?? "";
                        // A player the advice has no row for shows as "Not on your
                        // sheet": the card is up, without his name (blockProblems
                        // counts how many).
                        const unnamed = name === NOT_ON_SHEET;
                        if (name !== null && (unnamed || namesMatch(lot.name, name))) {
                            entry.unnamed = unnamed;
                            entry.seconds = (Date.now() - lot.at) / 1000;
                            entry.verdict =
                                (await panel.query(".otc-block-verdict b").catch(() => null)) ?? "";
                        }
                    }
                }
            }
            await page.waitForTimeout(standIn.auction ? 100 : 200);
        }
    }

    const watching = watch();
    try {
        await standIn.play(page, { limit, ourTurn, gapMs: GAP_MS, lotMs: LOT_MS });
    } catch (error) {
        found.problems.push(`Harness: the stand-in Sleeper failed: ${String(error).slice(0, 200)}`);
    }
    // A last look, after giving our side time to catch up with Sleeper's last picks.
    const end = Date.now() + GRACE;
    while (Date.now() < end && [...standIn.published.keys()].some((no) => !oursSeen.has(no)))
        await page.waitForTimeout(250);
    playing = false;
    await watching;
    const watchedMinutes = (Date.now() - begin) / MINUTE;
    await page.screenshot({ path: join(OUT, "room-at-end.png") }).catch(() => {});
    const panelText = await panel.text().catch(() => "");
    writeFileSync(join(OUT, "panel-at-end.txt"), scrub(panelText, SECRETS));
    const heard = await page.evaluate(() => window.__otcHeard).catch(() => null);
    judge({ ours, oursSeen, turns, lots, heard, watchedMinutes, panelText, spec });
}

function judge({ ours, oursSeen, turns, lots, heard, watchedMinutes, panelText, spec }) {
    const truth = standIn.truth();
    stats.picksPlayed = truth.length;
    stats.turns = turns.length;
    stats.watchedMinutes = Number(watchedMinutes.toFixed(2));
    stats.reads = {
        extension: standIn.reads.browser,
        server: standIn.reads.server,
        unknown: [...new Set(standIn.reads.unknown)].slice(0, 10),
    };
    stats.tap = heard === null ? null : { hints: heard.hints, blocks: heard.blocks.length };
    writeFileSync(
        join(OUT, "boards.json"),
        JSON.stringify({ sleeper: truth, ours: ours?.picks ?? [], turns, lots }, null, 2),
    );
    if (/server is busy|could not read this|sign in first/i.test(panelText)) {
        found.problems.push(
            `Panel: it says "${panelText.match(/server is busy|could not read this|sign in first/i)[0]}".`,
        );
    }
    if (ours === null) {
        found.problems.push("Server: our server never answered for the draft's board.");
        return;
    }
    found.problems.push(...compareBoards(truth, ours.picks, 6, "Sleeper"));
    const lag = lagReport(
        standIn.published,
        oursSeen,
        Date.now(),
        SLEEPER_LAG_LIMIT_SECONDS,
        "Sleeper",
    );
    stats.worstLagSeconds = Number(lag.worstSeconds.toFixed(1));
    stats.medianLagSeconds = Number(lag.medianSeconds.toFixed(1));
    found.problems.push(...lag.problems);
    const expected = standIn.auction
        ? turns.length
        : truth.filter((pick) => pick.slot === spec.mySlot).length;
    found.problems.push(...turnProblems(turns, expected));
    found.problems.push(
        ...socketProblems(standIn.announced, {
            hints: heard?.hints ?? 0,
            blocks: heard?.blocks.length ?? 0,
        }),
    );
    found.problems.push(...feedProblems(standIn.reads, watchedMinutes, standIn.auction));
    if (standIn.auction) {
        const seen = lots.filter((lot) => lot.seconds !== null).map((lot) => lot.seconds);
        seen.sort((a, b) => a - b);
        stats.lots = lots.length;
        stats.blockMedianSeconds =
            seen.length === 0 ? null : Number(seen[Math.floor(seen.length / 2)].toFixed(2));
        found.problems.push(...blockProblems(lots));
        found.problems.push(...priceProblems(truth, ours.picks));
    }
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
    await standIn?.close().catch(() => {});
    server?.kill("SIGKILL");
    process.exit(0);
}
