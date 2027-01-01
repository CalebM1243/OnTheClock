// Runs the browser checks (tests/e2e/*.e2e.mjs) of one part: `node scripts/run-e2e.mjs <part>`.
// A new check needs only its file: it joins "rest" by itself. The accessibility pass
// ("a11y", "light"), half the focus sweep ("keys"), the League pages ("league", "league2") and
// espn-league (it needs uv) are parts of their own, and the other long walks are spread over
// "slow", "walks", "text" and "boards"; everything else is "rest", with its longest files in
// "rest2". When "rest" nears its limit in CI (clients.yml), move its slowest files to whichever
// of those five has the most room.
//
// Files run a few at a time, each in its own process group. A file that fails does not stop
// the others; a file that outlasts the limit is killed together with the browser it started
// and counts as failed. Each file's output is printed in one piece when it ends.
//
// Four at a time: most of a check is a browser waiting, and a runner has four processors.
// The few that time what the browser does (CAREFUL) run afterwards, two at a time. Every
// file's time is printed at the end, slowest first. The process-group kill is for Linux (CI); on Windows only the file's own
// process is killed, and a browser it started can outlive it. The 4-minute limit is also the
// longest file's limit (league-pages ran about 3 minutes on CI): move it if that file grows.
import { spawn } from "node:child_process";
import { readdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const OWN_PARTS = {
    // Every screen on a dark device, and in "light" on a light one. Together they took 335 of
    // the 480 s one file may take (12-29).
    // sample came from "boards", where it took 141 of its 240 s (12-29).
    a11y: ["a11y.e2e.mjs", "sample.e2e.mjs"],
    light: ["a11y-light.e2e.mjs"],
    // Half of the focus sweep, with the job to itself ("slow" has the other half). It drives the
    // browser without a pause, so whatever walks beside it halves both: beside the other half,
    // and then beside a11y, it reached its 7 minutes (12-28); beside league-pages-2 it took 277 s,
    // not 154 (12-29). Put no second long walk here, or in "slow".
    keys: ["focus-sweep-2.e2e.mjs"],
    // The League pages in halves, each with half of the row taps, which are 38 s alone and took
    // over 120 in "rest" (12-29).
    league: [
        "league-pages.e2e.mjs",
        "row-taps.e2e.mjs",
        // The pages screens.mjs leaves out, looked at and pressed; about 105 s on four cores.
        // It came from "boards" on 1-1, where live-board then took 161 to 181 of its 180 s (it
        // takes about 110 without it). This part had two files and 136 s.
        "more-screens.e2e.mjs",
    ],
    league2: [
        "league-pages-2.e2e.mjs",
        "league-behaviour.e2e.mjs",
        "covered-cards.e2e.mjs",
        "row-taps-phone.e2e.mjs",
    ],
    // Its own job: the server writes its answers first, so it needs Python (uv).
    espn: ["espn-league.e2e.mjs", "espn-pages.e2e.mjs"],
    // The long walks drive the browser without a pause and a runner has four processors: more
    // than two or three in a job slow each other until one reaches the limit it stops itself at
    // (large-text 240 of 240 s, crowding 181 of 180, every-screen 299 of 300 on 12-28). So they
    // are spread: give a new long walk to the part with the fewest.
    // all-leagues came from "rest" when it took 460 of its 600 s.
    // "rest" reached 561 of its job's 600 s on a slow runner and was cut off (12-29): its
    // longest files are here and in "boards" (30 to 75 s each). Not site-frame: it is in
    // WEBKIT_FILES, which stay in "rest".
    text: [
        "large-text.e2e.mjs",
        "all-leagues.e2e.mjs",
        "keepers-fill.e2e.mjs",
        "new-pages-speed.e2e.mjs",
        "early-answers.e2e.mjs",
        "ask.e2e.mjs",
        "host-auction.e2e.mjs",
    ],
    boards: [
        "crowding.e2e.mjs",
        "live-board.e2e.mjs",
        "prep-players.e2e.mjs",
        "host.e2e.mjs",
        "open-pages.e2e.mjs",
        "first-screen.e2e.mjs",
    ],
    // Slowest first, so the last file started is a short one (23 to 76 s each, 12-26).
    slow: [
        // Walks every screen (screens.mjs); every-screen, its other half, is in "walks".
        "focus-sweep.e2e.mjs",
        "boot-guard.e2e.mjs",
        "espn-league-note.e2e.mjs",
        "by-hand-carry.e2e.mjs",
    ],
    // The next slowest, which walk many pages each (13 to 54 s each on CI, 12-27).
    walks: [
        "every-screen.e2e.mjs",
        "player-view.e2e.mjs",
        "google-signin.e2e.mjs",
        "try.e2e.mjs",
        "my-list.e2e.mjs",
        "league-tabs.e2e.mjs",
        "first-row.e2e.mjs",
        "draft-players.e2e.mjs",
        "failed-pages.e2e.mjs",
        // Every page at 1366 and 1920 px; about 95 s on four cores (12-30).
        "laptop-walk.e2e.mjs",
    ],
    // The longest of what was "rest", so that each half takes about 200 s (12-30: 294 to 426 s
    // as one). More files at a time does not help: the browsers keep four processors 89% busy.
    rest2: [
        "offline-lineup.e2e.mjs",
        "handcuffs.e2e.mjs",
        "board-side.e2e.mjs",
        "share-card.e2e.mjs",
        "sideways-draft.e2e.mjs",
        "more-pages.e2e.mjs",
        "practice-layout.e2e.mjs",
        "club-list.e2e.mjs",
        "front-page.e2e.mjs",
        "practice-again.e2e.mjs",
        "board-auction.e2e.mjs",
        "draft-opens.e2e.mjs",
        "draft-between.e2e.mjs",
        "trade-chart.e2e.mjs",
        "room-panel.e2e.mjs",
        "choices-reload.e2e.mjs",
        "laptop-side.e2e.mjs",
        "practice-hand.e2e.mjs",
        "lineup-wide.e2e.mjs",
        "widths.e2e.mjs",
        "alerts.e2e.mjs",
        "problem.e2e.mjs",
        // Runs last and alone (CAREFUL). It came from "walks", where it was 68 of 225 s.
        "offline.e2e.mjs",
    ],
};
export const PARTS = [
    "a11y",
    "light",
    "keys",
    "league",
    "league2",
    "espn",
    "slow",
    "walks",
    "text",
    "boards",
    "rest2",
    "rest",
];
// The checks that also run in WebKit (Safari's engine) as a part of their own, with
// OTC_ENGINE=webkit: `node scripts/run-e2e.mjs webkit`. They are also in "rest", which runs
// them in Chromium. Only checks that need no extension belong here. boot-guard joins once
// #1219 is fixed: it fails in WebKit for a real difference.
export const WEBKIT_FILES = [
    "dashboard.e2e.mjs",
    "prep-league.e2e.mjs",
    "kept-sheet.e2e.mjs",
    "practice-top.e2e.mjs",
    "site-frame.e2e.mjs",
    "turned.e2e.mjs",
    "sheets-by-touch.e2e.mjs",
    // Whether Safari's engine draws a bar page from the copy fetched ahead.
    "bar-ahead.e2e.mjs",
    "prep-list.e2e.mjs",
    // Whether Safari's engine leaves unseen pictures unfetched.
    "lazy-pictures.e2e.mjs",
];
const SIZE_LIMIT_MS = 4 * 60 * 1000;
// a11y walks every screen in dark and a11y-light in light (2.5 minutes each on four cores).
// focus-sweep presses every control on every screen, half in each of its two files, in different jobs (the
// whole took over 7 minutes on a loaded runner); each stops itself at 7.
const LONGER_LIMITS_MS = {
    "a11y.e2e.mjs": 8 * 60 * 1000,
    "a11y-light.e2e.mjs": 8 * 60 * 1000,
    "league-pages.e2e.mjs": 8 * 60 * 1000,
    "focus-sweep.e2e.mjs": 7.5 * 60 * 1000,
    // Stops itself at 7 minutes.
    "more-screens.e2e.mjs": 7.5 * 60 * 1000,
    "focus-sweep-2.e2e.mjs": 7.5 * 60 * 1000,
    "league-pages-2.e2e.mjs": 8 * 60 * 1000,
    // These two stop themselves at 5 and 4 minutes.
    "every-screen.e2e.mjs": 5.5 * 60 * 1000,
    "player-view.e2e.mjs": 4.5 * 60 * 1000,
};
const AT_ONCE = 4;
/** Files measured to need fewer neighbours, each with why. They run after the others. */
export const CAREFUL = {
    "smooth.e2e.mjs": "asks how fast a tap is answered on a slowed phone",
    "offline.e2e.mjs": "times how much the worker adds to opening a page",
    "odds-scrub.e2e.mjs": "drags a finger over a chart and reads each step as it is drawn",
};
const CAREFUL_AT_ONCE = 2;

/** The check files of `part` (names, in the order they run), from the file names in `names`. */
export function filesOf(part, names) {
    if (part === "webkit") return WEBKIT_FILES.filter((name) => names.includes(name));
    if (!PARTS.includes(part))
        throw new Error(`unknown part "${part}" (one of ${[...PARTS, "webkit"].join(", ")})`);
    const all = names.filter((name) => name.endsWith(".e2e.mjs")).sort();
    if (part !== "rest") return OWN_PARTS[part].filter((name) => all.includes(name));
    const owned = new Set(Object.values(OWN_PARTS).flat());
    return all.filter((name) => !owned.has(name));
}

/** Kill `child` and everything it started (the browser outlives a killed Node process). */
function killGroup(child) {
    try {
        process.kill(-child.pid, "SIGKILL");
    } catch {
        try {
            child.kill("SIGKILL");
        } catch {
            /* already gone */
        }
    }
}

/** Run one file; resolves with { file, ok, seconds, output, timedOut }. Never rejects. */
function runOne(command, args, file, limitMs, cwd, env) {
    return new Promise((done) => {
        const started = Date.now();
        let output = "";
        let timedOut = false;
        let settled = false;
        const finish = (ok) => {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            done({
                file,
                ok: ok && !timedOut,
                seconds: (Date.now() - started) / 1000,
                output,
                timedOut,
            });
        };
        const child = spawn(command, args, {
            cwd,
            env,
            detached: true,
            stdio: ["ignore", "pipe", "pipe"],
        });
        const timer = setTimeout(() => {
            timedOut = true;
            killGroup(child);
        }, limitMs);
        child.stdout.on("data", (chunk) => (output += chunk));
        child.stderr.on("data", (chunk) => (output += chunk));
        child.on("error", (error) => {
            output += `\n${error.message}`;
            finish(false);
        });
        child.on("close", (code) => finish(code === 0));
    });
}

/** `queue` through `run`, at most `atOnce` at a time. */
async function drain(queue, atOnce, run) {
    const left = [...queue];
    const worker = async () => {
        for (let file = left.shift(); file !== undefined; file = left.shift()) await run(file);
    };
    await Promise.all(Array.from({ length: Math.min(atOnce, left.length) }, worker));
}

/** Every file's time, slowest first: what the next move between parts is decided from. */
function timeTable(times) {
    const rows = [...times].sort((a, b) => b.seconds - a.seconds);
    return rows.map((r) => `  ${r.seconds.toFixed(1).padStart(6)} s  ${r.file}`).join("\n");
}

/**
 * Run `files` (each a path under `dir`) with `node`, `atOnce` at a time, then those in
 * `careful` with at most two. Returns the list of failed file names. `log` gets each
 * file's report as it ends, and all the times at the end.
 */
export async function runFiles(
    files,
    {
        dir,
        atOnce = AT_ONCE,
        limitMs,
        env = process.env,
        log = console.log,
        command = process.execPath,
        careful = CAREFUL,
    } = {},
) {
    if (files.length === 0) {
        log("no browser check files found");
        return { failed: ["(no files found)"], seconds: 0 };
    }
    const started = Date.now();
    const failed = [];
    const times = [];
    const run = async (file) => {
        const limit = limitMs ?? LONGER_LIMITS_MS[file] ?? SIZE_LIMIT_MS;
        const result = await runOne(command, [resolve(dir, file)], file, limit, dirname(dir), env);
        const verdict = result.ok ? "ok" : result.timedOut ? "TIMED OUT" : "FAILED";
        log(
            `\n===== ${file}: ${verdict} in ${result.seconds.toFixed(1)} s =====\n${result.output.trimEnd()}`,
        );
        times.push({ file, seconds: result.seconds });
        if (!result.ok) failed.push(file);
    };
    const alone = files.filter((file) => Object.hasOwn(careful, file));
    await drain(
        files.filter((file) => !alone.includes(file)),
        atOnce,
        run,
    );
    await drain(alone, Math.min(atOnce, CAREFUL_AT_ONCE), run);
    log(`\nSeconds per file, slowest first:\n${timeTable(times)}`);
    return { failed: failed.sort(), seconds: (Date.now() - started) / 1000 };
}

async function main() {
    const part = process.argv[2] ?? "";
    const dir = resolve(dirname(fileURLToPath(import.meta.url)), "../tests/e2e");
    const files = filesOf(part, readdirSync(dir));
    const env = part === "webkit" ? { ...process.env, OTC_ENGINE: "webkit" } : process.env;
    const { failed, seconds } = await runFiles(files, { dir, env });
    console.log(
        `\n${part}: ${files.length - failed.length} of ${files.length} passed in ${seconds.toFixed(0)} s`,
    );
    if (failed.length > 0) {
        console.log(`FAILED: ${failed.join(", ")}`);
        process.exit(1);
    }
}

if (process.argv[1] !== undefined && resolve(process.argv[1]) === fileURLToPath(import.meta.url))
    await main();
