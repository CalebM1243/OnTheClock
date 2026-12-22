/* global fetch, AbortSignal */
// The nightly live Sleeper check: what can be checked against Sleeper itself without
// an account. Signed out, Sleeper's public API answers and its draft page shows any
// draft's board, so a GitHub runner can open a real (finished, public) Sleeper draft
// with the built extension and this commit's server reading Sleeper itself, and check:
//
// - Sleeper's API still answers in the shape the test reads (`API:`);
// - the panel still appears on Sleeper's real draft page (`Panel:`): the addresses of
//   its draft pages and the page itself still suit the extension;
// - the extension still reads the picks from Sleeper in the browser and feeds them to
//   our server (`Feed:`): Sleeper still lets the extension read its API (CORS);
// - our board, from our server reading Sleeper, is Sleeper's board (`Board:`).
//
// What it can't check is a draft under way (the page's socket, timings, advice on our
// turns): that needs a signed-in Sleeper account in a mock draft, and is rehearsed on
// every run instead (rehearsal.mjs). docs/SLEEPER_MOCK_TEST.md tells the whole story.
//
//   node tests/sleeper-live/live.mjs
//
// Environment: OTC_OUT (folder for results), OTC_SLEEPER_LIVE_DRAFTS (comma-separated
// draft ids, first one that answers is used; default: the examples in Sleeper's API
// docs), OTC_CHROMIUM. Writes OTC_OUT/result.json and problems.txt like the rehearsal,
// and exits 0 whatever happened. Stopped at 8 minutes.
import { randomBytes } from "node:crypto";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Lets the browser's routes see the extension worker's own requests (Sleeper's API).
process.env.PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS = "1";
const { chromium } = await import("playwright-core");
const { panelOf } = await import("../e2e/panel.mjs");
const { compareBoards, scrub, verdict } = await import("../espn-live/checks.mjs");
const { truthFromApi } = await import("./checks.mjs");
const { configureExtension, launchBrowser, ourBoard, startServer } = await import("./harness.mjs");

const API = "https://api.sleeper.app/v1";
/** Public drafts from the examples in Sleeper's API docs (docs.sleeper.com): finished
 * 2018 drafts, there for years, readable by anyone. */
const DOC_DRAFTS = ["289646328508579840", "257270643320426496"];
const OUT = process.env.OTC_OUT ?? join(tmpdir(), "otc-sleeper-live");
mkdirSync(OUT, { recursive: true });
const TOKEN = randomBytes(24).toString("hex");
const SECRETS = [TOKEN];
const MINUTE = 60_000;
const HARD_LIMIT = 8 * MINUTE;
const WAIT = 60_000;
const started = Date.now();
const log = (...words) =>
    console.log(
        scrub(`[${((Date.now() - started) / 1000).toFixed(0)}s] ${words.join(" ")}`, SECRETS),
    );

const found = { skipped: null, problems: [] };
const stats = { mode: "live" };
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

async function readApi(path) {
    const answer = await fetch(`${API}${path}?_=${Date.now()}`, {
        signal: AbortSignal.timeout(20_000),
    });
    return { status: answer.status, body: answer.ok ? await answer.json() : null };
}

/** The first draft that Sleeper's API serves, read by the test itself (never by our
 * code, so a mistake of ours can't hide itself): its id and picks, or null. */
async function pickDraft() {
    const ids = (process.env.OTC_SLEEPER_LIVE_DRAFTS ?? DOC_DRAFTS.join(","))
        .split(",")
        .map((id) => id.trim())
        .filter((id) => /^\d{1,25}$/.test(id));
    const answers = [];
    for (const id of ids) {
        let draft;
        let picks;
        try {
            draft = await readApi(`/draft/${id}`);
            picks = await readApi(`/draft/${id}/picks`);
        } catch (error) {
            answers.push(`${error?.name ?? "error"}`);
            continue;
        }
        answers.push(`${draft.status}/${picks.status}`);
        if (draft.status !== 200 || picks.status !== 200) continue;
        if (draft.body === null || !Array.isArray(picks.body) || picks.body.length === 0) continue;
        const truth = truthFromApi(picks.body);
        if (truth.problems.length > 0) {
            found.problems.push(...truth.problems);
            return null;
        }
        stats.draft = { teams: draft.body.settings?.teams ?? null, picks: truth.picks.length };
        return { id, picks: truth.picks };
    }
    if (answers.every((answer) => answer === "404/404" || answer === "200/200")) {
        found.skipped = `none of the public drafts the check uses is on Sleeper any more (${answers.join(", ")}); set OTC_SLEEPER_LIVE_DRAFTS`;
    } else {
        found.problems.push(
            `API: Sleeper's API did not serve the public drafts the check reads (${answers.join(", ")}).`,
        );
    }
    return null;
}

async function main() {
    const draft = await pickDraft();
    if (draft === null) return;
    log(`Sleeper serves the public draft (${draft.picks.length} picks)`);
    const started_ = await startServer({
        sleeper: "live",
        token: TOKEN,
        // A real draft's page and log name real Sleeper accounts, and this repository's
        // artifacts are public: a live run keeps only result.json and problems.txt.
        logFile: join(mkdtempSync(join(tmpdir(), "otc-sleeper-log-")), "server.log"),
        secrets: SECRETS,
    });
    server = started_.child;
    const serverBase = started_.base;
    log("server up, reading Sleeper itself");
    context = await launchBrowser(chromium);
    // Nothing goes to OnTheClock's own server (the extension's default before setup).
    await context.route(/^https:\/\/ontheclock-production\.up\.railway\.app\//, (route) =>
        route.abort(),
    );
    const extensionReads = [];
    await context.route(`${API}/draft/${draft.id}/picks**`, async (route) => {
        const request = route.request();
        try {
            const response = await route.fetch();
            extensionReads.push({
                status: response.status(),
                cors: response.headers()["access-control-allow-origin"] ?? null,
                worker: request.serviceWorker() !== null,
            });
            await route.fulfill({ response });
        } catch {
            extensionReads.push({ status: 0, cors: null, worker: false });
            await route.abort().catch(() => {});
        }
    });
    const feeds = [];
    await context.route(`${serverBase}/api/v1/sleeper/drafts/*/feed`, async (route) => {
        feeds.push(route.request().method());
        await route.continue();
    });
    await configureExtension(context, serverBase, TOKEN);
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(String(error).slice(0, 200)));
    page.on("dialog", (dialog) => void dialog.dismiss().catch(() => {}));
    const cdp = await context.newCDPSession(page);
    const panel = panelOf(page, cdp);
    await page.goto(`https://sleeper.com/draft/nfl/${draft.id}`, {
        waitUntil: "domcontentloaded",
    });
    let until = Date.now() + WAIT;
    while (Date.now() < until && (await page.locator("#ontheclock-overlay").count()) === 0)
        await page.waitForTimeout(500);
    stats.pageAddressKept = new URL(page.url()).pathname === `/draft/nfl/${draft.id}`;
    if ((await page.locator("#ontheclock-overlay").count()) === 0) {
        found.problems.push(
            stats.pageAddressKept
                ? "Panel: the panel never appeared on Sleeper's draft page."
                : "Panel: Sleeper's draft page moved to another address, where the extension doesn't run (src/core/sleeper.ts draftIdFromUrl).",
        );
    }
    // Our board, from our server reading Sleeper: wait for all of it.
    let ours = null;
    until = Date.now() + WAIT;
    while (Date.now() < until) {
        ours = (await ourBoard(serverBase, draft.id, TOKEN)) ?? ours;
        if (ours !== null && ours.picks.length >= draft.picks.length) break;
        await page.waitForTimeout(2000);
    }
    // The extension's own read and feed: they start with the panel.
    until = Date.now() + 20_000;
    while (Date.now() < until && feeds.length === 0) await page.waitForTimeout(500);
    await page.waitForTimeout(3000); // the board on Sleeper's page, for the count below
    stats.sleeperPageCells = await page
        .locator(".cell.drafted")
        .count()
        .catch(() => null);
    stats.pageErrors = pageErrors.length;
    stats.extensionReads = extensionReads.length;
    stats.feeds = feeds.length;
    stats.ourBoard =
        ours === null ? null : { status: ours.status, feed: ours.feed, picks: ours.picks.length };
    const panelText = await panel.text().catch(() => "");
    if (/server is busy|could not read this|sign in first/i.test(panelText)) {
        found.problems.push(
            `Panel: it says "${panelText.match(/server is busy|could not read this|sign in first/i)[0]}".`,
        );
    }
    const good = extensionReads.filter((read) => read.status === 200);
    if (extensionReads.length === 0) {
        found.problems.push("Feed: the extension never read the draft's picks from Sleeper.");
    } else if (good.length === 0) {
        found.problems.push(
            `Feed: Sleeper answered the extension's reads with ${extensionReads[0].status}.`,
        );
    } else if (feeds.length === 0) {
        const cors = good[0].cors;
        found.problems.push(
            `Feed: the extension read Sleeper's picks but never fed them to our server (Sleeper's CORS header: ${cors === null ? "none" : JSON.stringify(cors)}).`,
        );
    }
    if (ours === null || ours.status !== 200) {
        found.problems.push(
            `Server: our server could not show the draft's board (${ours === null ? "no answer" : `HTTP ${ours.status}`}): it may no longer read Sleeper's API.`,
        );
        return;
    }
    found.problems.push(...compareBoards(draft.picks, ours.picks, 6, "Sleeper"));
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
