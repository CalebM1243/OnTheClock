/** The daily check that "See your own league first" on the front page still reads Sleeper
 * (issue #1988, docs/SLEEPER_MOCK_TEST.md): `node tests/live/front-peek.ts` from `clients/`.
 *
 * It reads a few real public leagues with the page's own functions (peek-read.ts,
 * peek-facts.ts) and asks for every answer with our site's `Origin`, since a browser refuses
 * one that doesn't allow it and node doesn't care.
 *
 * **The logs are public and these are strangers' leagues.** Only counts, "L1" and fixed
 * codes are printed: never a name, an id or any text from Sleeper, an error's included.
 *
 * Ends 0: all well. 1: the page is broken. 3: Sleeper was busy, which says nothing about
 * the page. `OTC_PEEK_BREAK=field|header` breaks the answers on purpose. */
import { resolve } from "node:path";

import { rosterOfUser, seasonFacts } from "../../src/dashboard/front/peek-facts.ts";
import {
  findLeagues,
  PeekError,
  readLeague,
  readLeagues,
  readState,
  SLEEPER,
  type Fetch,
  type PeekLeague,
  type PeekLeagueData,
  type PeekState,
} from "../../src/dashboard/front/peek-read.ts";

/** The draft and league Sleeper's own API documentation uses as examples
 * (backend/tests/sleeper_live/leagues.py starts from the same). */
export const DOC_DRAFTS = ["289646328508579840", "257270643320426496"];
export const DOC_LEAGUES = ["289646328504385536"];
export const LEAGUES = 3;
export const MAX_CALLS = 80;
/** A league costs the page its rosters, its people and up to 18 weeks. */
const LEAGUE_CALLS = 20;
const MAX_PEOPLE = 12;
const BUSY_WAIT_MS = 60_000;
const ANSWER_MS = 12_000;
const RUN_MS = 8 * 60_000;

export type Break = "field" | "header" | null;

export type Get = (
  url: string,
  init: { readonly headers: Record<string, string>; readonly signal: AbortSignal },
) => Promise<{
  readonly status: number;
  readonly headers: { get(name: string): string | null };
  json(): Promise<unknown>;
}>;

export interface Options {
  readonly get: Get;
  readonly origin: string;
  readonly broken?: Break;
  readonly wait?: (ms: number) => Promise<unknown>;
  readonly now?: () => number;
}

export interface Outcome {
  readonly status: "ok" | "broken" | "busy";
  /** What is printed: counts and fixed codes only. */
  readonly lines: readonly string[];
}

/** What the reads saw that the page's own functions can't say. */
interface Seen {
  calls: number;
  busy: boolean;
  noPermission: boolean;
  unreachable: boolean;
  spent: boolean;
}

const broken = (body: unknown): unknown =>
  JSON.parse(JSON.stringify(body).replaceAll('"fpts":', '"fpts_renamed":'));

/** The page's `fetch`: one request at a time, counted, with our `Origin`, each answer's
 * permission looked at, a busy Sleeper asked once more after a minute. */
function reader(options: Options, seen: Seen): Fetch {
  const wait = options.wait ?? ((ms: number) => new Promise((done) => setTimeout(done, ms)));
  const now = options.now ?? Date.now;
  const started = now();
  let queue: Promise<unknown> = Promise.resolve();
  const send = async (url: string): ReturnType<Get> => {
    if (seen.busy || seen.calls >= MAX_CALLS || now() - started > RUN_MS) {
      seen.spent ||= !seen.busy;
      throw new Error("not asked");
    }
    seen.calls += 1;
    // Our own time limit: the page's began while this one still waited for its turn.
    return options.get(url, {
      headers: { Origin: options.origin },
      signal: AbortSignal.timeout(ANSWER_MS),
    });
  };
  const isBusy = (status: number): boolean => status === 429 || status >= 500;
  const ask = async (url: string): ReturnType<Fetch> => {
    let answer = await send(url);
    if (isBusy(answer.status)) {
      await wait(BUSY_WAIT_MS);
      answer = await send(url);
      if (isBusy(answer.status)) seen.busy = true;
    }
    const allowed = answer.headers.get("access-control-allow-origin");
    const covered = allowed === "*" || allowed === options.origin;
    if (!isBusy(answer.status) && (!covered || options.broken === "header"))
      seen.noPermission = true;
    const body: unknown = answer.status === 200 ? await answer.json() : null;
    return {
      ok: answer.status >= 200 && answer.status < 300,
      status: answer.status,
      json: () => Promise.resolve(options.broken === "field" ? broken(body) : body),
    };
  };
  return (url) => {
    const next = queue.then(() =>
      ask(url).catch((error: unknown) => {
        if (!seen.spent && !seen.busy) seen.unreachable = true;
        throw error;
      }),
    );
    queue = next.catch(() => null);
    return next;
  };
}

const record = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};

async function raw(fetcher: Fetch, path: string): Promise<unknown> {
  const answer = await fetcher(`${SLEEPER}${path}`, { signal: AbortSignal.timeout(ANSWER_MS) });
  return answer.ok ? answer.json() : null;
}

/** Owners' ids from the documentation's examples. */
async function people(fetcher: Fetch): Promise<readonly string[]> {
  const ids = new Set<string>();
  for (const draft of DOC_DRAFTS) {
    const order = record(record(await raw(fetcher, `/draft/${draft}`)).draft_order);
    Object.keys(order).forEach((id) => ids.add(id));
  }
  for (const league of DOC_LEAGUES) {
    const users = await raw(fetcher, `/league/${league}/users`);
    for (const user of Array.isArray(users) ? users : []) {
      const id = record(user).user_id;
      if (typeof id === "string") ids.add(id);
    }
  }
  return [...ids].filter((id) => /^\d{1,25}$/.test(id));
}

const played = (league: PeekLeague): boolean =>
  league.status === "in_season" || league.status === "post_season" || league.status === "complete";

interface Looked {
  /** What the page didn't get from this league; empty when it got everything. */
  readonly missing: readonly string[];
  /** Wins, losses and a result in some week: a league without opponents has none. */
  readonly hasRecord: boolean;
}

/** Everything the card draws from, held against what a played league must have. */
function look(data: PeekLeagueData, state: PeekState, userId: string): Looked {
  const facts = seasonFacts(data, state, userId);
  const mine = rosterOfUser(data.rosters, userId);
  const scored = [...data.weeks.values()].some((week) => week.some((entry) => entry.points > 0));
  const missing = [
    data.rosters.length < 2 ? "no-teams" : null,
    data.managers.every((one) => one.name === "A manager") ? "no-people" : null,
    // Under 1, not 0: with the whole part renamed, the hundredths would still be there.
    data.rosters.every((one) => one.points < 1) ? "no-points" : null,
    scored ? null : "no-scores",
    mine === null || facts === null || facts.place < 1 ? "no-place" : null,
  ].filter((code): code is string => code !== null);
  const hasRecord =
    data.rosters.some((one) => one.wins > 0) &&
    data.rosters.some((one) => one.losses > 0) &&
    (facts?.weeks.some((week) => week.result !== null) ?? false);
  return { missing, hasRecord };
}

/** One person as the page would read them: found by name, then one of their played leagues;
 * `null` when they have none. */
async function visit(fetcher: Fetch, userId: string, done: Set<string>): Promise<Looked | null> {
  const name = record(await raw(fetcher, `/user/${userId}`)).username;
  if (typeof name !== "string" || name === "") return null;
  const found = await findLeagues(fetcher, name);
  const fresh = (all: readonly PeekLeague[]): PeekLeague | undefined =>
    all.find((league) => played(league) && !done.has(league.leagueId));
  // Before September a renewed league has nothing to show yet: last season's has.
  const league =
    fresh(found.leagues) ??
    fresh(await readLeagues(fetcher, found.user.userId, found.state.previousSeason));
  if (league === undefined) return null;
  done.add(league.leagueId);
  const data = await readLeague(fetcher, league, found.state, found.user.userId);
  return look(data, found.state, found.user.userId);
}

/** The first thing the reads themselves saw wrong, if any. */
function trouble(seen: Seen): string | null {
  if (seen.noPermission) return "no-permission-header";
  if (seen.busy) return "busy";
  if (seen.unreachable) return "unreachable";
  return null;
}

function codeOf(error: unknown): string {
  if (!(error instanceof PeekError)) return "crash";
  // "busy" from the page without a busy status: an answer it couldn't make sense of.
  return { busy: "unreadable", offline: "unreadable", "unknown-user": "name-not-found" }[
    error.problem
  ];
}

async function visits(fetcher: Fetch, seen: Seen, lines: string[]): Promise<string | null> {
  await readState(fetcher);
  const looked: Looked[] = [];
  const done = new Set<string>();
  let failed: string | null = null;
  for (const userId of (await people(fetcher)).slice(0, MAX_PEOPLE)) {
    if (looked.length >= LEAGUES || seen.calls + LEAGUE_CALLS > MAX_CALLS) break;
    if (seen.busy || seen.spent) break;
    try {
      const one = await visit(fetcher, userId, done);
      if (one === null) continue;
      looked.push(one);
      lines.push(`L${looked.length}: ${one.missing.join(",") || "ok"}`);
    } catch (error) {
      failed = codeOf(error);
      lines.push(`one person: ${failed}`);
    }
  }
  lines.push(`leagues: ${looked.length}`);
  if (looked.length === 0) return failed ?? "no-league";
  const whole = looked.filter((one) => one.missing.length === 0);
  // One thin or abandoned league is Sleeper's business; none whole is the page's.
  if (whole.length === 0) return looked[0]?.missing[0] ?? "no-league";
  return looked.some((one) => one.hasRecord) ? null : "no-records";
}

/** The whole check. Never throws, and says nothing that came from Sleeper. */
export async function checkFrontPeek(options: Options): Promise<Outcome> {
  const seen: Seen = {
    calls: 0,
    busy: false,
    noPermission: false,
    unreachable: false,
    spent: false,
  };
  const lines: string[] = [];
  let code: string | null;
  try {
    code = await visits(reader(options, seen), seen, lines);
  } catch (error) {
    code = codeOf(error);
  }
  // What the wire showed explains more than what was missing after it.
  code = trouble(seen) ?? code;
  const status = code === null ? "ok" : code === "busy" ? "busy" : "broken";
  lines.push(`calls: ${seen.calls}`, `result: ${status}${code === null ? "" : ` (${code})`}`);
  return { status, lines };
}

const EXIT = { ok: 0, broken: 1, busy: 3 } as const;

if (process.argv[1] !== undefined && resolve(process.argv[1]) === import.meta.filename) {
  const asked = process.env.OTC_PEEK_BREAK;
  const outcome = await checkFrontPeek({
    get: (url, init) => fetch(url, init),
    origin: new URL(process.env.OTC_URL || "https://ontheclock-production.up.railway.app").origin,
    broken: asked === "field" || asked === "header" ? asked : null,
  });
  console.log(outcome.lines.join("\n"));
  process.exitCode = EXIT[outcome.status];
}
