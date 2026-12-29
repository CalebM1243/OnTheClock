/** Every page's call to our server, against the same ways of getting no usable answer. */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as account from "../src/account/load";
import * as board from "../src/board/load";
import * as sheet from "../src/cheatsheet/load";
import { fetchTags } from "../src/core/tags";
import * as dynasty from "../src/dynasty/load";
import * as keepers from "../src/keepers/load";
import * as league from "../src/league/load";
import { loadAlerts, sendAlerts } from "../src/league/phone-alerts";
import * as trade from "../src/league/trade-load";
import * as practice from "../src/practice/load";
import * as rewind from "../src/rewind/load";
import { loadScouting } from "../src/scouting/load";
import { loadStats } from "../src/stats/load";

type Fetch = (url: string, init: { headers: Record<string, string> }) => Promise<unknown>;
type Run = (fetch: any, base: string, token: string) => Promise<unknown>;

const SAFE = "https://s.test";
const KEY = "k".repeat(24);
const format = { teams: 12, lineup: "1qb", scoring: "ppr" } as never;
const sheetServer = (fetch: Fetch, base: string, token: string) =>
  ({ fetch, baseUrl: base, token, sleep: () => Promise.resolve() }) as never;

const LOADERS: Record<string, Run> = {
  account: (f, b, t) => account.loadAccount(f, b, t),
  board: (f, b, t) => board.loadBoard(f, b, t, format),
  cheatsheet: (f, b, t) => sheet.loadBoard(sheetServer(f, b, t), "1"),
  dynasty: (f, b, t) => dynasty.loadValues(f, b, t, format),
  keepers: (f, b, t) => keepers.findPlayers(f, b, t, "ab"),
  league: (f, b, t) => league.loadUserLeagues(f, b, t, "casey"),
  practice: (f, b, t) => practice.call({ fetch: f, baseUrl: b, token: t }, "/x"),
  rewind: (f, b, t) => rewind.loadSeasons(f, b, t),
  scouting: (f, b, t) => loadScouting(f, b, t, "1"),
  stats: (f, b, t) => loadStats(f, b, t),
  trade: (f, b, t) => trade.loadTradeLeague(f, b, t, "sleeper", "1", "casey"),
  alerts: (f, b, t) => loadAlerts(f, b, t),
  sendAlerts: (f, b, t) => sendAlerts(f, b, t, "test", {}),
  tags: (f, b, t) => fetchTags(f, b, t),
};

interface Seen {
  readonly result: string;
  /** Whether the key went with the request; `null`: no request. */
  readonly sent: boolean | null;
}

const answer = (status: number, body: unknown) => ({
  status,
  json: () => Promise.resolve(body),
});
const HOST = { status: "error", code: 404, message: "Application not found" };

const CASES: Record<string, { base?: string; token?: string; reply: () => Promise<unknown> }> = {
  "off 404": { reply: () => Promise.resolve(answer(404, HOST)) },
  "off 502": { reply: () => Promise.resolve(answer(502, undefined)) },
  "401 with a key": { reply: () => Promise.resolve(answer(401, { detail: "no" })) },
  "401 without": { token: "", reply: () => Promise.resolve(answer(401, { detail: "no" })) },
  "unsafe address": {
    base: "http://s.test",
    reply: () => Promise.resolve(answer(401, { detail: "no" })),
  },
  "no connection": { reply: () => Promise.reject(new TypeError("down")) },
  "never answers": { reply: () => new Promise(() => undefined) },
  "body never ends": {
    reply: () => Promise.resolve({ status: 200, json: () => new Promise(() => undefined) }),
  },
};

async function run(loader: Run, name: string): Promise<Seen> {
  const one = CASES[name];
  if (one === undefined) throw new Error(name);
  let sent: boolean | null = null;
  const fetch = (_url: string, init: { headers: Record<string, string>; signal?: AbortSignal }) => {
    sent = init.headers.Authorization !== undefined;
    // As a real fetch: an abort ends the wait for the answer and for its body.
    const cut = new Promise<never>((_ok, fail) => {
      init.signal?.addEventListener("abort", () => fail(new Error("aborted")));
    });
    return Promise.race([one.reply(), cut]).then((got) => {
      const real = got as { status: number; json: () => Promise<unknown> };
      return { status: real.status, json: () => Promise.race([real.json(), cut]) };
    });
  };
  const running = loader(fetch, one.base ?? SAFE, one.token ?? KEY);
  await vi.advanceTimersByTimeAsync(200_000);
  return { result: JSON.stringify(await running), sent };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe.each(Object.keys(LOADERS))("%s", (name) => {
  it.each(Object.keys(CASES))("%s", async (kind) => {
    expect(await run(LOADERS[name] as Run, kind)).toMatchSnapshot();
  });
});

/** Outside `extension/`, only these build the header themselves: they ask again and again, or
 * send a report, with rules of their own. */
const OWN_RULES = new Set([
  "core/ask.ts",
  "core/presence.ts",
  "core/sleeper-feed.ts",
  "dashboard/espn-drafts.tsx",
  "dashboard/espn-refind.ts",
  "problem/load.ts",
  // Fire and forget: no answer is read, so none of ask's timeouts or words (#1345).
  "core/web-outbox.ts",
]);

describe("the access key", () => {
  it("is put on a request in one place", () => {
    const src = join(__dirname, "../src");
    const builds = readdirSync(src, { recursive: true, encoding: "utf8" })
      .map((file) => file.replace(/\\/g, "/"))
      .filter((file) => /\.tsx?$/.test(file) && !file.startsWith("extension/"))
      .filter((file) => /Authorization\b.*(Bearer|=)/.test(readFileSync(join(src, file), "utf8")));
    expect(builds.filter((file) => !OWN_RULES.has(file))).toEqual([]);
  });
});
