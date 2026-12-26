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
import { checkFixed, checkKnown, faultsOnPage, FIXED, isFaultStatus, KNOWN } from "./checks.ts";
import { SLOTS } from "./league.ts";
import { makeNfl } from "./nfl.ts";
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
  /** Set the lineup the page suggests. */
  readonly follow?: true;
}

/** What the League page's first tab is called through the year. */
const FIRST_TAB = ["Your draft", "This week", "Off-season"];

const MOMENTS: readonly Moment[] = [
  {
    name: "before the draft",
    at: "2027-08-24T13:00:00-05:00",
    tabs: ["Your draft"],
    expect: /Your draft is in 4 days/,
  },
  {
    name: "week 1",
    at: "2027-09-07T10:00:00-05:00",
    tabs: ["This week", "Lineup", "Waivers", "Trades"],
    expect: /week 1\b/i,
    follow: true,
  },
  {
    name: "week 5, byes",
    at: "2027-10-10T11:20:00-05:00",
    tabs: ["This week", "Lineup", "Waivers"],
    expect: /week 5\b/i,
    follow: true,
  },
  {
    name: "week 10",
    at: "2027-11-14T11:20:00-06:00",
    tabs: ["This week", "Lineup"],
    expect: /week 10\b/i,
    follow: true,
  },
  {
    name: "first playoff week",
    at: "2027-12-15T10:00:00-06:00",
    tabs: ["This week", "Waivers"],
    expect: /week 15\b/i,
    follow: true,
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
  },
  {
    name: "off-season",
    at: "2028-03-05T12:00:00-06:00",
    tabs: ["Off-season"],
    expect: /season is over/,
  },
  { name: "next August", at: "2028-08-15T12:00:00-05:00", tabs: ["Off-season"], expect: /./ },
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

async function moveClock(at: string): Promise<void> {
  offset = Date.parse(at) - Date.now();
  const answer = await fetch(`${APP}/_step?at=${encodeURIComponent(at)}`, { method: "POST" });
  if (!answer.ok) throw new Error(`could not move the clock: ${answer.status}`);
}

/** Wait until the page has stopped saying that it is working. */
async function settle(page: Page): Promise<void> {
  const busy =
    /(Reading|Building|Ranking|Working|Loading|Looking|Checking|Opening|Grading|Simulating|Playing|Replaying)[^\n]*…|Working out/;
  await sleep(250);
  for (let i = 0; i < 200; i++) {
    // The first screen the build drew, and grey shapes, stand for words still to come.
    const drawn = await page.locator("#app [data-boot], .ots-skel").count();
    if (drawn === 0 && !busy.test(await page.locator("body").innerText())) return;
    await sleep(100);
  }
}

async function openTab(page: Page, name: string): Promise<void> {
  const bar = page.locator(".ot-tabbar");
  const button = bar.getByRole("button", { name, exact: true });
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

async function watch(context: BrowserContext, moment: string, run: Run): Promise<void> {
  await context.route(
    (url) => url.hostname !== "127.0.0.1",
    (route) =>
      /sleepercdn|espncdn/.test(route.request().url())
        ? route.fulfill({ status: 200, contentType: "image/svg+xml", body: SVG })
        : route.abort(),
  );
  context.on("page", (page) =>
    page.on("pageerror", (e) => run.faults.push(`${moment}: page error: ${e.message}`)),
  );
  context.on("request", (request) => asked.add(request));
  context.on("requestfinished", (request) => asked.delete(request));
  context.on("requestfailed", (request) => asked.delete(request));
  context.on("response", (response) => {
    const url = response.url();
    if (url.startsWith(APP) && !url.includes("/auth/session") && isFaultStatus(response.status())) {
      run.faults.push(`${moment}: ${response.status()} ${url.slice(APP.length, APP.length + 120)}`);
    }
  });
}

async function visit(page: Page, moment: Moment, sleeper: Sleeper, run: Run): Promise<void> {
  await page.goto(`${APP}/app/league/#lineup/sleeper/${LEAGUE_ID}/${USERNAME}`);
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
  const slug = moment.at.slice(0, 10);
  for (const tab of moment.tabs) {
    try {
      await openTab(page, tab);
    } catch {
      run.faults.push(`${moment.name}: no way to ${tab}`);
      continue;
    }
    await settle(page);
    const text = (await page.locator("body").innerText()).replace(/\n+/g, " | ");
    const sidewaysPixels = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    const name = `${slug}-${tab.replace(/\W/g, "")}`;
    writeFileSync(join(OUT, `${name}.txt`), text.replaceAll(" | ", "\n"));
    await page.screenshot({ path: join(OUT, `${name}.png`), fullPage: true });
    const expect = FIRST_TAB.includes(tab) ? moment.expect : undefined;
    run.faults.push(
      ...faultsOnPage({
        moment: moment.name,
        tab,
        text,
        sidewaysPixels,
        ...(expect ? { expect } : {}),
      }),
    );
  }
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
  if (moment.follow) await followLineup(page, sleeper);
}

async function main(): Promise<void> {
  const began = Date.now();
  mkdirSync(OUT, { recursive: true });
  const data = mkdtempSync(join(tmpdir(), "season-"));
  const sleeper = new Sleeper(makeNfl());
  const run: Run = { faults: [], still: [] };
  const unknown = new Set<string>();
  const standIn = serve(sleeper, clock, (path) => unknown.add(path));
  await new Promise<void>((done) => standIn.listen(APP_PORT + 1, "127.0.0.1", done));
  const server = startServer(data);
  let browser: Awaited<ReturnType<typeof launchBrowser>> | undefined;
  try {
    browser = await launchBrowser();
    await waitForServer(server.log);
    if (!(await fetch(`${APP}/_allow`, { method: "POST" })).ok)
      throw new Error("could not invite the person");
    let signedIn: Awaited<ReturnType<BrowserContext["storageState"]>> | undefined;
    for (const moment of MOMENTS) {
      await moveClock(moment.at);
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
      await watch(context, moment.name, run);
      try {
        await visit(await context.newPage(), moment, sleeper, run);
      } catch (error) {
        run.faults.push(`${moment.name}: ${String(error).split("\n")[0]}`);
      }
      signedIn = await context.storageState();
      await context.close();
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
