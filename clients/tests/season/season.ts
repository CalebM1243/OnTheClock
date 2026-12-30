/** The short season: one made-up Sleeper league on a phone at nine moments of a year, in a
 * real browser against the real server, with a moved clock. `npm run test:season`.
 *
 * Fails on a page error, a 4xx or 5xx answer (a 409 is planned), a broken value, sideways
 * scroll, a missing tab, a page that does not know the time of year, or a known fault that
 * has gone. Keeps a picture and the text of every page in test-results/season/. */
import { spawn, type ChildProcess } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { devices, type BrowserContext, type Page, type Request } from "playwright-core";

import { launchBrowser } from "../e2e/browser.mjs";
import { EARLY_PAGES, earlyFaults, extensionRead, type Stage } from "./before.ts";
import { ESPN_LEAGUE_ID, espnRead } from "./espn.ts";
import { checkFixed, checkKnown, faultsOnPage, FIXED, isFaultStatus, KNOWN } from "./checks.ts";
import { SLOTS } from "./league.ts";
import { makeNfl } from "./nfl.ts";
import {
  ELSEWHERE,
  MORE_PAGES,
  rowFaults,
  TAB_WORDS,
  unlisted,
  type MorePage,
  type When,
} from "./pages.ts";
import { LEAGUE_ID, serve, Sleeper, USERNAME } from "./sleeper.ts";

const ROOT = resolve(import.meta.dirname, "../..");
const OUT = resolve(ROOT, "test-results/season");
const APP_PORT = Number(process.env.SEASON_PORT ?? 8610);
const APP = `http://127.0.0.1:${APP_PORT}`;
const STAND_IN = `http://127.0.0.1:${APP_PORT + 1}`;
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>';

interface Moment {
  readonly name: string;
  /** Chicago time, with its offset. */
  readonly at: string;
  readonly tabs: readonly string[];
  readonly expect: RegExp;
  /** Before the season or after it; else a week is being played. */
  readonly when?: When;
  /** Set the lineup the page suggests. */
  readonly follow?: true;
  /** Both leagues are over: their standings and champion must read the same. */
  readonly compare?: true;
  /** The league as ESPN: the extension reads it `readAgo` minutes before the pages open. */
  readonly espn?: { readonly readAgo: number };
  /** The ESPN league before week 1 (before.ts): its own pages, and what is sent. */
  readonly stage?: Stage;
}

const SLEEPER = `sleeper/${LEAGUE_ID}/${USERNAME}`;
const ESPN = `espn/${ESPN_LEAGUE_ID}`;
const FRESH = { readAgo: 0 };
/** Phones looking at once. */
const LANES = 4;
/** CI plays the season in two jobs side by side (`SEASON_HALF` 1 and 2). Both play every
 * moment; each looks at every other page, and checks the More list and the filed faults at
 * every other moment. Unset: everything. */
const HALF = Number(process.env.SEASON_HALF ?? 0);
if (![0, 1, 2].includes(HALF)) throw new Error("SEASON_HALF is 1 or 2");
const TABS = ["This week", "Lineup", "Waivers", "Trades"];

/** What the League page's first tab is called through the year. */
const FIRST_TAB = ["Your league", "This week", "Off-season"];

const MOMENTS: readonly Moment[] = [
  {
    name: "ESPN renewed, no date",
    at: "2027-06-10T12:00:00-05:00",
    tabs: [],
    expect: /./,
    when: "before",
    espn: FRESH,
    stage: "renewed",
  },
  {
    name: "ESPN draft date set",
    at: "2027-07-20T12:00:00-05:00",
    tabs: [],
    expect: /./,
    when: "before",
    espn: FRESH,
    stage: "dated",
  },
  {
    name: "ESPN draft order set",
    at: "2027-08-23T12:00:00-05:00",
    tabs: [],
    expect: /./,
    when: "before",
    espn: FRESH,
    stage: "ordered",
  },
  {
    name: "before the draft",
    at: "2027-08-24T13:00:00-05:00",
    tabs: ["Your league"],
    expect: /Draft in 4 days/,
    when: "before",
  },
  {
    name: "ESPN drafted, no week yet",
    at: "2027-08-30T12:00:00-05:00",
    tabs: [],
    expect: /./,
    espn: FRESH,
    stage: "drafted",
  },
  {
    name: "week 1",
    at: "2027-09-07T10:00:00-05:00",
    tabs: ["This week", "Lineup", "Waivers", "Trades"],
    expect: /week 1\b/i,
    follow: true,
  },
  {
    name: "ESPN week 1",
    at: "2027-09-07T10:05:00-05:00",
    tabs: TABS,
    expect: /week 1\b/i,
    espn: FRESH,
  },
  {
    name: "week 5, byes",
    at: "2027-10-10T11:20:00-05:00",
    tabs: ["This week", "Lineup", "Waivers"],
    expect: /week 5\b/i,
    follow: true,
  },
  {
    name: "ESPN week 5, byes",
    at: "2027-10-10T11:25:00-05:00",
    tabs: TABS,
    expect: /week 5\b/i,
    espn: FRESH,
  },
  {
    name: "week 10",
    at: "2027-11-14T11:20:00-06:00",
    tabs: ["This week", "Lineup"],
    expect: /week 10\b/i,
    follow: true,
  },
  {
    name: "ESPN Sunday, games on",
    at: "2027-11-14T12:40:00-06:00",
    tabs: TABS,
    expect: /week 10\b/i,
    espn: { readAgo: 20 },
  },
  {
    name: "first playoff week",
    at: "2027-12-15T10:00:00-06:00",
    tabs: ["This week", "Waivers"],
    expect: /week 15\b/i,
    follow: true,
  },
  {
    name: "ESPN first playoff week",
    at: "2027-12-15T10:05:00-06:00",
    tabs: TABS,
    expect: /week 15\b/i,
    espn: FRESH,
  },
  {
    name: "title game",
    at: "2028-01-02T11:20:00-06:00",
    tabs: ["This week", "Lineup"],
    expect: /week 17\b|season is over/i,
    follow: true,
  },
  {
    name: "after the final",
    at: "2028-01-05T10:00:00-06:00",
    tabs: ["Off-season", "Lineup"],
    expect: /season is over/,
    when: "over",
  },
  {
    name: "ESPN after the final",
    at: "2028-01-05T10:05:00-06:00",
    tabs: ["Off-season", ...TABS.slice(1)],
    expect: /season is over/,
    espn: FRESH,
    compare: true,
    when: "over",
  },
  {
    name: "week 18, the league over",
    at: "2028-01-09T11:20:00-06:00",
    tabs: ["Off-season"],
    expect: /season is over/,
    when: "over",
  },
  {
    name: "the day after the Super Bowl",
    at: "2028-02-14T10:00:00-06:00",
    tabs: ["Off-season"],
    expect: /season is over/,
    when: "over",
  },
  {
    name: "off-season",
    at: "2028-03-05T12:00:00-06:00",
    tabs: ["Off-season"],
    expect: /season is over/,
    when: "over",
  },
  {
    name: "first of June",
    at: "2028-06-01T12:00:00-05:00",
    tabs: ["Off-season"],
    expect: /season is over/,
    when: "over",
  },
  {
    name: "next August",
    at: "2028-08-15T12:00:00-05:00",
    tabs: ["Off-season"],
    expect: /./,
    when: "over",
  },
];

/** The season's time now: the moment last set, ticking on with the real clock. */
let offset = Date.parse(MOMENTS[0]?.at ?? "") - Date.now();
const clock = () => Date.now() + offset;

const sleep = (ms: number) => new Promise<void>((done) => setTimeout(done, ms));

function startServer(data: string): { child: ChildProcess; log: () => string } {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    APP_PORT: String(APP_PORT),
    STAND_IN,
    SEASON_START: MOMENTS[0]?.at,
    TZ: "UTC",
    ONTHECLOCK_ENVIRONMENT: "local",
    ONTHECLOCK_PUBLIC_URL: APP,
    ONTHECLOCK_SIGNUP: "open",
    ONTHECLOCK_GOOGLE_CLIENT_ID: "stand-in",
    ONTHECLOCK_GOOGLE_CLIENT_SECRET: "stand-in-secret",
    ONTHECLOCK_SLEEPER_BASE_URL: `${STAND_IN}/v1`,
    ONTHECLOCK_SLEEPER_PROJECTIONS_URL: STAND_IN,
    ONTHECLOCK_ADVICE_PROJECTIONS: "sleeper",
    ONTHECLOCK_RAIN: "false",
    ONTHECLOCK_API_REQUESTS_PER_MINUTE: "100000",
    ONTHECLOCK_DASHBOARD_DIR: resolve(ROOT, "dist/dashboard"),
    ONTHECLOCK_MODELS_DIR: join(data, "models"),
    ONTHECLOCK_ACCOUNTS_DB: join(data, "accounts.sqlite3"),
    ONTHECLOCK_KEPT_DIR: join(data, "kept"),
    ONTHECLOCK_OWN_WEEK_DIR: join(data, "own"),
    ONTHECLOCK_REWIND_DIR: join(data, "rewind"),
    ONTHECLOCK_DATA_KEY: "season-test-only-key-season-test-only-key",
    ONTHECLOCK_IMPORT_SALT: "ab".repeat(30),
    // Nothing leaves this computer: any other address fails at once.
    HTTPS_PROXY: "http://127.0.0.1:9",
    https_proxy: "http://127.0.0.1:9",
    HTTP_PROXY: "",
    http_proxy: "",
    NO_PROXY: "127.0.0.1",
    no_proxy: "127.0.0.1",
  };
  const python = process.env.SEASON_PYTHON ?? resolve(ROOT, "../backend/.venv/bin/python");
  const child = spawn(python, [resolve(import.meta.dirname, "server.py")], {
    cwd: resolve(ROOT, "../backend"),
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let text = "";
  child.stdout?.on("data", (chunk: Buffer) => (text += chunk.toString()));
  child.stderr?.on("data", (chunk: Buffer) => (text += chunk.toString()));
  child.on("error", (error) => (text += error.message));
  return { child, log: () => text };
}

async function waitForServer(log: () => string): Promise<void> {
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(`${APP}/healthz`)).ok) return;
    } catch {
      /* not up yet */
    }
    await sleep(500);
  }
  throw new Error(`the server did not start:\n${log().slice(-3000)}`);
}

const before = (at: string, minutes: number) =>
  new Date(Date.parse(at) - minutes * 60_000).toISOString();

async function moveClock(at: string): Promise<void> {
  offset = Date.parse(at) - Date.now();
  const answer = await fetch(`${APP}/_step?at=${encodeURIComponent(at)}`, { method: "POST" });
  if (!answer.ok) throw new Error(`could not move the clock: ${answer.status}`);
}

/** Whether an answer from the server is still on its way to this page. */
function awaited(page: Page): boolean {
  return [...unanswered].some(
    (request) => request.url().startsWith(`${APP}/api/`) && request.frame().page() === page,
  );
}

/** Wait until the page has stopped saying that it is working, and has every answer it asked
 * for: a page can read as finished while the answer that changes it is still on its way (it
 * opens with what it showed last, or shows one part's "nothing" before the other part came). */
async function settle(page: Page): Promise<void> {
  const busy =
    /(Reading|Building|Ranking|Working|Loading|Looking|Checking|Opening|Grading|Simulating|Playing|Replaying)[^\n]*…|Working out/;
  await sleep(250);
  let quiet = 0;
  for (let i = 0; i < 200; i++) {
    // The first screen the build drew, and grey shapes, stand for words still to come.
    const drawn = await page.locator("#app [data-boot], .ots-skel").count();
    const done =
      drawn === 0 && !awaited(page) && !busy.test(await page.locator("body").innerText());
    // Two looks in a row: one answer can set off the next question.
    quiet = done ? quiet + 1 : 0;
    if (quiet === 2) return;
    await sleep(100);
  }
}

async function openTab(page: Page, name: string): Promise<void> {
  const bar = page.locator(".ot-tabbar");
  const button = bar.getByRole("button", { name: TAB_WORDS[name] ?? name, exact: true });
  if (await button.count()) await button.click();
  else {
    await bar.getByRole("button", { name: "More", exact: true }).click();
    await page
      .locator(".otl-menu button, .otl-more button, main button")
      .filter({ hasText: name })
      .first()
      .click();
  }
  await sleep(300);
}

/** What the extension does: check the read against the server's model, then send it as the
 * signed-in person. */
async function sendEspn(sleeper: Sleeper, moment: Moment, cookie: string, run: Run) {
  // In week 1 the draft part is sent again beside the weekly ones, as the extension does.
  const draft =
    moment.stage !== undefined || moment.name === "ESPN week 1"
      ? await extensionRead(sleeper, moment.stage ?? "drafted")
      : [];
  const read =
    moment.stage === undefined
      ? [...draft.filter(([route]) => route === "practice"), ...espnRead(sleeper, clock())]
      : draft;
  for (const [route, snapshot] of read) {
    const body = JSON.stringify(snapshot);
    const headers = { "content-type": "application/json", cookie, origin: APP };
    const checked = await fetch(`${APP}/_model?route=${route}`, { method: "POST", headers, body });
    if (!checked.ok)
      throw new Error(
        `the model check failed: ${checked.status} ${(await checked.text()).slice(0, 300)}`,
      );
    const { faults } = (await checked.json()) as { faults: string[] };
    run.faults.push(...faults.map((fault) => `${moment.name}: ${route} upload: ${fault}`));
    const sent = await fetch(`${APP}/api/v1/espn/leagues/${ESPN_LEAGUE_ID}/${route}`, {
      method: "POST",
      headers,
      body,
    });
    if (!sent.ok) {
      const why = (await sent.text()).slice(0, 300);
      run.faults.push(`${moment.name}: ${route} upload refused: ${sent.status} ${why}`);
    }
  }
}

/** Start the best lineup the page suggests, in the league model. */
async function followLineup(page: Page, sleeper: Sleeper): Promise<void> {
  const answer = await page.evaluate(async (url) => {
    const response = await fetch(url);
    return { status: response.status, body: (await response.json()) as unknown };
  }, `/api/v1/sleeper/leagues/${LEAGUE_ID}/lineup?user=${USERNAME}`);
  if (answer.status !== 200) return;
  const body = answer.body as {
    week: number;
    best: { slot: string; player: { playerId: string } | null }[];
  };
  const left = [...body.best];
  const starters = SLOTS.map((slot) => {
    const i = left.findIndex((entry) => entry.slot.replace(" ", "_") === slot);
    return i < 0 ? null : (left.splice(i, 1)[0]?.player?.playerId ?? null);
  });
  sleeper.league.setLineup(body.week, starters);
}

interface Run {
  readonly faults: string[];
  readonly still: string[];
}

/** Requests with no answer yet: named when a page never gets past waiting. */
const asked = new Set<Request>();

/** Requests whose answer hasn't begun to arrive: what `settle` waits for. A body the page
 * never reads keeps a request out of "finished", so this ends at the answer. */
const unanswered = new Set<Request>();

const WEEKLY_PART = /\/api\/v1\/espn\/leagues\/\d+\/(lineup|waivers|scouting|story)\b/;

async function watch(context: BrowserContext, at: Moment, run: Run): Promise<void> {
  const moment = at.name;
  const early = at.stage !== undefined;
  await context.route(
    (url) => url.hostname !== "127.0.0.1",
    (route) =>
      /sleepercdn|espncdn/.test(route.request().url())
        ? route.fulfill({ status: 200, contentType: "image/svg+xml", body: SVG })
        : route.abort(),
  );
  if (process.env.SLOW)
    await context.route(
      (url) => url.hostname === "127.0.0.1" && url.pathname.startsWith("/api/v1/"),
      async (route) => {
        await sleep(Number(process.env.SLOW));
        await route.continue().catch(() => undefined);
      },
    );
  context.on("page", (page) =>
    page.on("pageerror", (e) => run.faults.push(`${moment}: page error: ${e.message}`)),
  );
  context.on("request", (request) => {
    asked.add(request);
    unanswered.add(request);
  });
  context.on("requestfinished", (request) => asked.delete(request));
  context.on("requestfailed", (request) => {
    asked.delete(request);
    unanswered.delete(request);
  });
  context.on("response", (response) => {
    unanswered.delete(response.request());
    const url = response.url();
    // A league with no weekly part yet answers 404 for it, and the page says so in words.
    if (early && response.status() === 404 && WEEKLY_PART.test(url)) return;
    if (url.startsWith(APP) && !url.includes("/auth/session") && isFaultStatus(response.status())) {
      run.faults.push(`${moment}: ${response.status()} ${url.slice(APP.length, APP.length + 120)}`);
    }
  });
}

/** One page to open: a tab, a page under More, or a page elsewhere. */
type Job =
  | { readonly tab: string }
  | { readonly more: MorePage }
  | { readonly label: string; readonly path: string };

const jobsAt = (moment: Moment): Job[] =>
  moment.stage
    ? EARLY_PAGES.map(([label, path]) => ({ label, path }))
    : [
        ...moment.tabs.map((tab) => ({ tab })),
        ...MORE_PAGES.map((more) => ({ more })),
        ...ELSEWHERE.map(([label, path]) => ({ label, path })),
      ];

const leaguePath = (moment: Moment) => `#lineup/${moment.espn ? ESPN : SLEEPER}`;

/** The names of the rows under More. */
async function moreRowNames(page: Page): Promise<string[]> {
  await openTab(page, "More");
  await settle(page);
  const rows = page.locator(".otl-menu button");
  await rows.first().waitFor();
  return rows.evaluateAll((all) => all.map((row) => row.getAttribute("aria-label") ?? ""));
}

/** Open a page under More by its address, or by its row where no address opens it.
 * `false`: there is neither, which pages.ts must have explained (see rowFaults). */
async function openMore(page: Page, moment: Moment, more: MorePage): Promise<boolean> {
  const league = moment.espn ? ESPN : SLEEPER;
  await page.goto(`${APP}/app/league/#${more.hash}/${league}`);
  await sleep(100);
  const title = page.locator("h1").filter({ hasText: more.label });
  if (await title.count()) return true;
  const row = page.locator(`.otl-menu button[aria-label="${more.label}"]`);
  if (!(await moreRowNames(page)).includes(more.label)) return false;
  await row.click();
  return true;
}

/** Open the page of a job; its name, or `undefined` where there is nothing to open. */
async function openJob(page: Page, moment: Moment, job: Job): Promise<string | undefined> {
  if ("tab" in job) {
    if (!page.url().includes("/app/league/")) await page.goto(`${APP}/app/league/`);
    await openTab(page, job.tab);
    return job.tab;
  }
  if ("more" in job) {
    return (await openMore(page, moment, job.more)) ? job.more.label : undefined;
  }
  await page.goto(APP + job.path);
  await sleep(100);
  return job.label;
}

/** The page's words and sideways scroll; its words are kept, and a picture when it is wrong. */
async function judge(page: Page, moment: Moment, name: string, run: Run): Promise<void> {
  await settle(page);
  // The row of tabs says "This week" or "Off-season" over every page: not the page's words.
  const bar = page.locator(".ot-tabbar");
  const tabs = (await bar.count()) ? await bar.innerText() : "";
  const body = (await page.locator("body").innerText()).replace(tabs, "");
  const text = body.replace(/\n+/g, " | ");
  const sidewaysPixels = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  const slug = `${moment.at.slice(0, 10)}${moment.espn ? "-espn" : ""}-${name.replace(/\W/g, "")}`;
  writeFileSync(join(OUT, `${slug}.txt`), body);
  const first = FIRST_TAB.includes(name);
  const faults = faultsOnPage({
    moment: moment.name,
    tab: name,
    text,
    sidewaysPixels,
    when: moment.when ?? "season",
    ...(first ? { expect: moment.expect } : {}),
  });
  if (moment.stage) {
    const errors = await page.locator(".ots-problem, .otd-problem").count();
    // A phone draws the league's name from `data-name` (CSS), which is not page text.
    const names = await page
      .locator("[data-name]")
      .evaluateAll((all) => all.map((e) => e.getAttribute("data-name") ?? ""));
    const all = `${names.join(" ")} | ${text}`;
    faults.push(
      ...earlyFaults({
        where: `${moment.name}, ${name}`,
        page: name,
        text: all,
        errorCards: errors,
      }),
    );
  }
  if (faults.length) await page.screenshot({ path: join(OUT, `${slug}.png`), fullPage: true });
  run.faults.push(...faults);
}

async function lookAt(page: Page, moment: Moment, jobs: readonly Job[], run: Run): Promise<void> {
  for (const job of jobs) {
    try {
      const name = await openJob(page, moment, job);
      if (name !== undefined) await judge(page, moment, name, run);
    } catch (error) {
      const what = "tab" in job ? job.tab : "more" in job ? job.more.label : job.label;
      run.faults.push(`${moment.name}: no way to ${what} (${String(error).split("\n")[0]})`);
    }
  }
}

/** What one league says of the season: each team's standings row, and the champion. */
async function outcome(page: Page, league: string): Promise<string[]> {
  await page.goto(`${APP}/app/league/#lineup/${league}`);
  await settle(page);
  await openTab(page, "Standings");
  await settle(page);
  const rows = page.locator(".otl-stand > li");
  await rows.first().waitFor();
  const teams = (await rows.allInnerTexts()).map((row) => row.replace(/\s+/g, " "));
  await openTab(page, "Season recap");
  await settle(page);
  const recap = await page.locator("body").innerText();
  const champion = recap.match(/^Champion\n+(.+)$/m)?.[1];
  return [...teams, `champion: ${champion ?? "not said"}`];
}

/** The same teams, players and scores went in, so the same season must come out. */
async function compareLeagues(page: Page, run: Run): Promise<void> {
  const sleeper = await outcome(page, SLEEPER);
  const espn = await outcome(page, ESPN);
  // Twelve teams and the champion, line for line.
  const differ = sleeper.length !== 13 || sleeper.join("\n") !== espn.join("\n");
  if (differ) {
    run.faults.push(
      `the leagues disagree. Sleeper: ${sleeper.join(" / ")}. ESPN: ${espn.join(" / ")}`,
    );
  }
}

/** Open the League page for the moment's league, signing in where the phone hasn't. */
async function arrive(page: Page, moment: Moment, run: Run): Promise<void> {
  await page.goto(`${APP}/app/league/${leaguePath(moment)}`);
  await settle(page);
  const signIn = page.getByRole("link", { name: "Sign in with Google" }).first();
  if (await signIn.count()) {
    await signIn.click();
    await page.waitForURL((url) => url.origin === APP && !url.pathname.startsWith("/api/"));
    await settle(page);
    // What a signed-out visitor is answered before signing in is planned. Only at this
    // moment: a 401 from an earlier one, when the person was signed in, stays.
    const planned = `${moment.name}: 401 `;
    run.faults.splice(0, run.faults.length, ...run.faults.filter((f) => !f.startsWith(planned)));
  }
}

/** The More list's rows and the moment's known and fixed faults (checkPages), and its lineup. */
async function checkMoment(page: Page, moment: Moment, sleeper: Sleeper, run: Run): Promise<void> {
  await arrive(page, moment, run);
  if (HALF === 0 || MOMENTS.indexOf(moment) % 2 === HALF - 1) await checkPages(page, moment, run);
  // In both halves: the next moments are played from the lineup set here.
  if (moment.follow) await followLineup(page, sleeper);
}

async function checkPages(page: Page, moment: Moment, run: Run): Promise<void> {
  const rows = await moreRowNames(page);
  const buttons = await page.locator(".ot-tabbar button").allInnerTexts();
  run.faults.push(
    ...rowFaults(rows, moment.when ?? "season", moment.espn !== undefined, buttons).map(
      (f) => `${moment.name}: ${f}`,
    ),
  );
  for (const known of KNOWN.filter((entry) => entry.moment === moment.name)) {
    await page.goto(APP + known.path);
    await settle(page);
    // The page can open with what it showed last (league/kept.ts): the fault, if it is still
    // there, comes with the new answer.
    const body = page.locator("body");
    for (let i = 0; i < 80 && !known.pattern.test(await body.innerText()); i++) await sleep(100);
    const { still, fault } = checkKnown(known, await body.innerText());
    if (still) run.still.push(still);
    // What the page said instead, in the log: the check can't tell why the words are gone.
    if (fault) {
      const waiting = [...asked].map((request) => request.url().replace(APP, ""));
      const says = await body.innerText();
      run.faults.push(`${fault}; the page says: ${says}; still asked: ${waiting.join(", ")}`);
    }
  }
  for (const fixed of FIXED.filter((entry) => entry.moment === moment.name)) {
    await page.goto(APP + fixed.path);
    await settle(page);
    const fault = checkFixed(fixed, await page.locator("body").innerText());
    if (fault) run.faults.push(fault);
  }
}

type Browser = Awaited<ReturnType<typeof launchBrowser>>;
type SignedIn = Awaited<ReturnType<BrowserContext["storageState"]>>;

/** `work` on a new phone at the season's time; what the phone has stored afterwards. */
async function onPhone(
  browser: Browser,
  moment: Moment,
  signedIn: SignedIn | undefined,
  run: Run,
  work: (page: Page) => Promise<void>,
): Promise<SignedIn> {
  const { defaultBrowserType: _, ...phone } = devices["iPhone 13"];
  const context = await browser.newContext({
    ...phone,
    deviceScaleFactor: 1,
    timezoneId: "America/Chicago",
    colorScheme: "dark",
    ...(signedIn ? { storageState: signedIn } : {}),
  });
  context.setDefaultTimeout(8000);
  await context.clock.install({ time: new Date(clock()) });
  await watch(context, moment, run);
  try {
    await work(await context.newPage());
  } catch (error) {
    run.faults.push(`${moment.name}: ${String(error).split("\n")[0]}`);
  }
  const state = await context.storageState();
  await context.close();
  return state;
}

async function main(): Promise<void> {
  const began = Date.now();
  mkdirSync(OUT, { recursive: true });
  const data = mkdtempSync(join(tmpdir(), "season-"));
  const sleeper = new Sleeper(makeNfl());
  const run: Run = { faults: unlisted(), still: [] };
  const unknown = new Set<string>();
  const standIn = serve(sleeper, clock, (path) => unknown.add(path));
  await new Promise<void>((done) => standIn.listen(APP_PORT + 1, "127.0.0.1", done));
  const server = startServer(data);
  let browser: Browser | undefined;
  try {
    browser = await launchBrowser();
    await waitForServer(server.log);
    if (!(await fetch(`${APP}/_allow`, { method: "POST" })).ok)
      throw new Error("could not invite the person");
    // The extension sends as the signed-in person, so sign in before the first moment.
    let signedIn: SignedIn | undefined = await onPhone(
      browser,
      MOMENTS[0] as Moment,
      undefined,
      run,
      (page) => arrive(page, MOMENTS[0] as Moment, run),
    );
    for (const moment of MOMENTS) {
      if (moment.espn) {
        await moveClock(before(moment.at, moment.espn.readAgo));
        // Weeks pass between the early moments: the sign-in may have run out.
        if (moment.stage) {
          signedIn = await onPhone(browser, moment, signedIn, run, (page) =>
            arrive(page, moment, run),
          );
        }
        const cookie = signedIn?.cookies.map((c) => `${c.name}=${c.value}`).join("; ") ?? "";
        sleeper.league.draftIfDue(clock());
        await sendEspn(sleeper, moment, cookie, run);
      }
      await moveClock(moment.at);
      // Each moment has many pages: several phones look at once.
      const jobs = jobsAt(moment).filter((_, i) => HALF === 0 || i % 2 === HALF - 1);
      await Promise.all(
        Array.from({ length: LANES }, (_, lane) => {
          const mine = jobs.filter((_, i) => i % LANES === lane);
          return onPhone(browser as Browser, moment, signedIn, run, async (page) => {
            await arrive(page, moment, run);
            await lookAt(page, moment, mine, run);
          });
        }),
      );
      // What the next moment starts from must not depend on which page a lane saw last, which
      // moves with every page added: the app remembers it.
      signedIn = await onPhone(browser, moment, signedIn, run, (page) => arrive(page, moment, run));
      // Alone, after the others: setting the lineup changes what they would read.
      // Before week 1 there is no More list and nothing filed to look for.
      if (!moment.stage) {
        await onPhone(browser, moment, signedIn, run, (page) =>
          checkMoment(page, moment, sleeper, run),
        );
      }
      if (moment.compare) {
        await onPhone(browser, moment, signedIn, run, (page) => compareLeagues(page, run));
      }
      console.log(`seen: ${moment.name}`);
    }
  } finally {
    await browser?.close();
    server.child.kill();
    standIn.close();
    rmSync(data, { recursive: true, force: true });
  }
  for (const path of unknown) run.faults.push(`the stand-in has no answer for ${path}`);
  if (run.faults.length) writeFileSync(join(OUT, "server.log"), server.log());
  console.log("Known faults still there:", [...new Set(run.still)]);
  console.log(run.faults.length ? "FAULTS:" : "No new faults.", [...new Set(run.faults)]);
  console.log(`season: ${((Date.now() - began) / 1000).toFixed(0)} s`);
  process.exitCode = run.faults.length ? 1 : 0;
}

await main();
