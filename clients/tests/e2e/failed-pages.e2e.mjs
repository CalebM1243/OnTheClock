/**
 * Every page with the server answering 503 (issue #2980): the block names that page, no
 * sentence is said twice, there is a "Try again", and the league's bar shows no settings
 * nobody read. A new page under More needs a line in SAYS with the words of its own row;
 * any other new page needs one too if it reads from the server.
 *
 *   npm run build:dashboard && node tests/e2e/failed-pages.e2e.mjs
 *
 * Nothing reaches the internet.
 */
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dist = join(root, "dist/dashboard");
const rows = join(root, "src/league/pages");
const LEAGUE = "1180208371531350016";
const LIMIT_MS = 240_000;
const AT_ONCE = 4;

/** Pages under More whose own code words the failure better than their row does. */
const OWN_WORDS = {
    "all-rosters": "your league's rosters",
    draft: "your draft picks",
    "injury-luck": "injury luck",
};

/** The other pages: what follows "We couldn't load ". */
const SAYS = {
    account: "your account",
    ages: "how old the best are",
    away: "your list",
    board: "the Board",
    career: "your career",
    corrections: "the corrections",
    "depth-watch": "the list of changes",
    "draft-class": "the draft class",
    dynasty: "dynasty values",
    grade: "your grade",
    handcuffs: "your running backs",
    hindsight: "your drafts",
    host: "the player list",
    "how-long-out": "injury counts",
    injuries: "the practice report",
    leaders: "the week's scores",
    milestones: "the milestones",
    monday: "your Monday mock",
    moves: "the list of moves",
    "near-the-goal": "these chances",
    "next-season": "early picks",
    "nfl-playoffs": "the playoff bracket",
    offenses: "the offenses",
    outlook: "game weather",
    picks: "this week's games",
    "player-stats": "stats",
    "playoff-pool": "the playoff pool",
    practice: "your league",
    preseason: "the preseason",
    rankings: "rankings",
    record: "your record",
    rewind: "your drafts",
    roles: "playing time",
    rookies: "the rookies",
    rounds: "what each round gives",
    schedule: "the schedule",
    scoring: "your league's rankings",
    scouting: "the scouting report",
    "season-values": "the season",
    season: "your season",
    seasons: "the best seasons",
    standings: "the standings",
    stats: "the results",
    steady: "these players",
    streamers: "the grid",
    "sunday-plan": "this week's games",
    sunday: "the scores",
    survivor: "the chances",
    "team-names": "your players",
    "this-or-that": "the players",
    today: "the news",
    touchdowns: "the touchdown numbers",
    // The old address is now the Trade values page.
    "trade-check": "the trade values",
    "trade-chart": "the trade values",
    trending: "today's adds and drops",
    try: "the quick draft",
    "who-is-it": "today's puzzle",
    "with-without": "the splits",
    yearbook: "your season",
};

/** Pages under More whose whole content is one row, "<part> didn't load." */
const ROWS = { players: "The players", "nfl-games": "NFL games" };

/** Pages under More only some leagues have: this one opens them on This week. */
const NOT_HERE = new Set(["dynasty-roster", "whos-left"]);

const watchdog = setTimeout(() => {
    console.error("e2e: failed pages still running after four minutes, giving up");
    process.exit(2);
}, LIMIT_MS);

const leaguePages = readdirSync(rows)
    .filter((name) => name.endsWith(".json"))
    .map((name) => JSON.parse(readFileSync(join(rows, name), "utf8")))
    .map((row) => ({
        path: `league/#${row.id}/sleeper/${LEAGUE}`,
        name: row.id,
        says: NOT_HERE.has(row.id) ? "this week" : (OWN_WORDS[row.id] ?? row.what),
    }));
const otherPages = readdirSync(dist)
    .filter((name) => statSync(join(dist, name)).isDirectory())
    .filter((name) => name !== "league" && existsSync(join(dist, name, "index.html")))
    .map((name) => ({ path: `${name}/`, name, says: SAYS[name] }));

async function read(browser, base, path) {
    const context = await browser.newContext({
        viewport: { width: 390, height: 844 },
        serviceWorkers: "block",
    });
    const page = await context.newPage();
    await page.route(/sleepercdn|espncdn|api\.sleeper/, (route) => route.abort());
    await page.route("**/api/v1/**", (route) =>
        route.request().url().includes("/api/v1/auth")
            ? route.fulfill({ json: { google: false, signedIn: false } })
            : route.fulfill({ status: 503, json: { detail: "" } }),
    );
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
    await page.goto(`${base}/app/${path}`);
    // Drawn, and nothing left loading.
    await page
        .waitForFunction(
            () =>
                !document.querySelector("otc-boot, .ots-skel, [data-loading]") &&
                (document.querySelector("h1") ?? null) !== null,
            null,
            { timeout: 8_000 },
        )
        .catch(() => undefined);
    await page.waitForTimeout(700);
    const seen = await page.evaluate(() => ({
        text: document.body.innerText,
        titles: [...document.querySelectorAll(".ots-problem-title")].map((t) => t.innerText),
        again: [...document.querySelectorAll("button")].filter(
            (b) => b.offsetParent && /try again/i.test(b.innerText),
        ).length,
    }));
    await context.close();
    return seen;
}

const TROUBLE = /went wrong|didn't load|couldn't|isn't answering|can't read/i;

/** Sentences about a failure that the page says more than once. */
function twice(text) {
    const said = text
        .replace(/ \(\d{3}\)/g, "")
        .split(/\n+|(?<=[.!?])\s+/)
        .map((line) => line.trim())
        .filter((line) => TROUBLE.test(line));
    return said.filter((line, i) => said.indexOf(line) !== i);
}

const server = await serve(dist, "/app");
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchBrowser();
try {
    const jobs = [...leaguePages, ...otherPages];
    const wrong = [];
    const reader = async () => {
        for (let job = jobs.shift(); job !== undefined; job = jobs.shift()) {
            const { text, titles, again } = await read(browser, base, job.path);
            const say = (what) => wrong.push(`${job.name}: ${what}`);
            for (const line of twice(text)) say(`said twice: ${line}`);
            if (/check these/.test(text)) say("shows settings nobody read");
            if (job.says !== undefined) {
                const row = ROWS[job.name];
                const said = row !== undefined && text.includes(`${row} didn't load.`);
                if (!said && !titles.some((title) => title.endsWith(` ${job.says}`)))
                    say(`no block says it couldn't load ${job.says}: ${titles.join(" / ")}`);
                if (again === 0) say("no Try again");
            } else if (titles.length > 0) say(`needs a line in SAYS: ${titles.join(" / ")}`);
        }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, reader));
    for (const line of wrong.sort()) console.log(`FAIL ${line}`);
    check(wrong.length === 0, `${leaguePages.length + otherPages.length} pages say their failures`);
} finally {
    clearTimeout(watchdog);
    await browser.close();
    server.close();
}
