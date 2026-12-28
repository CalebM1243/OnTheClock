/**
 * Fetching a league's waiver advice
 * (`GET /api/v1/sleeper/leagues/{league}/waivers?user=`) and what each answer means
 * for the page. No browser globals here: the page passes its own `fetch`.
 */
import { kindIn, type Kind } from "../site/league-kind";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { daysBetween } from "../core/days";
import type { HostCheckable } from "../core/host-answer";
import { siteDown, YAHOO_AGAIN, YAHOO_DOWN, YAHOO_FIRST } from "../site/problem-words";

export { YAHOO_DOWN };
import { BAD_ANSWER, NEEDS_HTTPS, UNREACHABLE, errorText } from "../core/words";
import type {
  EspnLeagueKept,
  RivalriesOut,
  SleeperUserLeague,
  TransactionCard,
  WaiverAdvice,
  YahooLeagueListed,
  YahooSetupOut,
} from "../core/api.gen";
import { keepEspnLeagues } from "../site/espn-names";
import { noMovesIn, playIn, type NoMoves, type Play } from "./play";
import { beforeWeekOne, noMatchupsSentence, seasonOverOf, seasonOverSentence } from "./season-over";

import { leagueIdFromInput, seenMark, validUsername, YAHOO_LEAGUE } from "./choice";
import { advicePath, ESPN_LEAGUES, formatPath } from "./paths";

export * from "./choice";

export type LeagueFetch = (
  url: string,
  init: {
    headers: Record<string, string>;
    signal?: AbortSignal;
    credentials?: "same-origin";
    method?: "GET" | "POST" | "PUT" | "DELETE";
    body?: string;
  },
) => Promise<{
  status: number;
  json(): Promise<unknown>;
  clone?(): { text(): Promise<string> };
}>;

export type Loaded =
  | { readonly kind: "ok"; readonly advice: WaiverAdvice }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | {
      readonly kind: "problem";
      readonly message: string;
      /** An error on our side: asking again may fix it. */
      readonly retry?: true;
    }
  /** Not a failure: the answer is a week behind and only the person can bring it up to
   * date (an ESPN league has to be opened on ESPN again). Shown calmly, not in red.
   * `over`: the season is over; `waiting`: the season starts with week 1. Neither has
   * anything to try again, so neither has a button. */
  | {
      readonly kind: "stale";
      readonly message: string;
      readonly over?: true;
      readonly waiting?: true;
    };

export const LOAD_TIMEOUT_MS = 30_000;

/** What a page says of a drafted league the server calls not ready (before week 1). */
export const BEFORE_WEEK_ONE = "Your season starts with week 1. This page opens then.";

/** What a page says of a league whose season Sleeper's state has moved past. */
export const SEASON_OVER_TEXT = "This season is over. The pages under More still work.";

/** The start of what the server says of a drafted league before week 1 when it knows the
 * day of the first game ("Your season starts with week 1. The first game is Thursday,
 * September 9."): shown as it is. */
const WEEK_ONE_DATED = "your season starts with week 1.";

/** What the server says (as `detail`) of a league that is drafted but not yet playing. */
const BEFORE_SEASON_DETAILS = new Set([
  "waiver advice is for the regular season",
  "lineup advice is for the regular season",
  "trades are analyzed in the regular season",
  "trade ideas are for the current regular season",
  "this league is not playing this season",
]);

/** What a 409 means: the season is over, it hasn't begun (nothing to do but wait), or
 * the server wants a look again. */
export interface NotReady {
  readonly message: string;
  readonly mode: "over" | "waiting" | "again";
}

/** What a Sleeper league that hasn't drafted is told by Lineup, Waivers and Trades when the
 * league's state didn't arrive in time to hide them (issue #1228): nothing to look again for. */
export const NOT_DRAFTED_TEXT =
  "This league hasn't drafted yet. Lineup and pickups start once it has.";

/** A 409's words (its parsed JSON, read once): the calm sentence only when the server says
 * the season hasn't begun; the season-over sentences as they are; otherwise the server's
 * own words (an ESPN read a week behind), with a way to look again. */
export function notReady(json: unknown): NotReady {
  const over = seasonOverSentence(json);
  if (over !== null) return { message: over, mode: "over" };
  const text = (json as { detail?: unknown } | null)?.detail;
  if (typeof text !== "string" || text === "" || text.length > 300) {
    return { message: "This isn't ready yet. Try again soon.", mode: "again" };
  }
  const said = text.trim().toLowerCase();
  if (said === "this league's season is over") return { message: SEASON_OVER_TEXT, mode: "over" };
  if (BEFORE_SEASON_DETAILS.has(said)) return { message: BEFORE_WEEK_ONE, mode: "waiting" };
  if (said === "this league hasn't drafted yet")
    return { message: NOT_DRAFTED_TEXT, mode: "waiting" };
  if (said.startsWith(WEEK_ONE_DATED)) return { message: text, mode: "waiting" };
  return { message: text, mode: "again" };
}
export const LOST_REQUEST = UNREACHABLE;
export const TOO_MANY = "Too many tries from here. Wait a minute.";

export type Answer = HostCheckable;

/** One GET to the server with the key (only to a secure server). Never throws; gives
 * up after `timeoutMs`. */
export type Failure = Exclude<Loaded, { kind: "ok" }>;

export async function request<R>(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path: string,
  read: (answer: Answer, sentToken: string) => Promise<R | Failure>,
  timeoutMs: number,
): Promise<R | Failure> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {},
    timeoutMs,
    async (answer, { secure, sent }): Promise<R | Failure> => {
      const loaded =
        answer.status === CONNECT_YAHOO
          ? connectYahoo(await answer.json().catch(() => null))
          : answer.status === 503
            ? await named(answer, sent, read)
            : await read(answer, sent);
      return isNeedsKey(loaded) && !secure ? { kind: "problem", message: NEEDS_HTTPS } : loaded;
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

/** A 503 that was Sleeper's or ESPN's says so, in place of "Something went wrong on our
 * side". A page's own words for it stay. */
async function named<R>(
  answer: Answer,
  sent: string,
  read: (answer: Answer, sentToken: string) => Promise<R | Failure>,
): Promise<R | Failure> {
  const json: unknown = await answer.json().catch(() => null); // once: a body reads only once
  if (yahooIsDown(503, json)) return { kind: "problem", message: YAHOO_DOWN, retry: true };
  const found = await read({ status: 503, json: () => Promise.resolve(json) }, sent);
  const said = siteDown(503, (json as { detail?: unknown } | null)?.detail);
  const failed = found as { kind?: string; message?: string };
  if (said === null || failed.kind !== "problem" || failed.message !== errorText(503)) return found;
  return { ...(found as object), message: said } as R | Failure;
}

/** A Sleeper league's advice, read by the server. Never throws. */
export function loadAdvice(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  username: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  refresh = false,
): Promise<Loaded> {
  const path = advicePath("sleeper", leagueId, username.trim()) + (refresh ? "&refresh=true" : "");
  return request(fetchFn, baseUrl, token, path, (a, t) => readAnswer(a, t, SLEEPER_404), timeoutMs);
}

/** An ESPN league's advice, as the server kept it from the extension's last read. */
export function loadEspnAdvice(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded> {
  const path = advicePath("espn", leagueId, null);
  const read = async (answer: Answer, sent: string): Promise<Loaded> => {
    if (answer.status !== 409) return readAnswer(answer, sent, ESPN_404);
    const over = await seasonOverOf(answer);
    return over !== null
      ? { kind: "stale", message: over, over: true }
      : { kind: "stale", message: ESPN_REOPEN };
  };
  return request(fetchFn, baseUrl, token, path, read, timeoutMs);
}

export type LoadedUserLeagues =
  { readonly kind: "ok"; readonly leagues: readonly SleeperUserLeague[] } | Failure;

export const NO_SLEEPER_USER = "No Sleeper user by that name. Your team's name won't work here.";
export const SLEEPER_DOWN =
  "Sleeper isn't answering right now. Paste your league's link below, or try again in a minute.";

/** The leagues a Sleeper user is in this season, for the picker. Never throws. */
export function loadUserLeagues(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  username: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  /** Also last season's leagues that weren't renewed (`lastSeason`): for the league list
   * only, since none of them is a league being played. */
  withLast = false,
): Promise<LoadedUserLeagues> {
  const path =
    `/api/v1/sleeper/users/${encodeURIComponent(username.trim())}/leagues` +
    (withLast ? "?last=true" : "");
  return request<LoadedUserLeagues>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 503 || answer.status === 502) {
        return { kind: "problem", message: SLEEPER_DOWN };
      }
      if (answer.status !== 200) return failure(answer.status, sent, NO_SLEEPER_USER);
      const body = await answer.json();
      return Array.isArray(body) && body.every(looksLikeUserLeague)
        ? { kind: "ok", leagues: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

function looksLikeUserLeague(value: unknown): value is SleeperUserLeague {
  if (typeof value !== "object" || value === null) return false;
  const league = value as Record<string, unknown>;
  return (
    typeof league.leagueId === "string" &&
    leagueIdFromInput(league.leagueId) === league.leagueId &&
    typeof league.name === "string"
  );
}

/** A league of the list; `draftAt` (ms) is known only where the two lists were joined. */
export type ListedEspnLeague = EspnLeagueKept & { readonly draftAt?: number | null };

export type LoadedLeagues =
  { readonly kind: "ok"; readonly leagues: readonly ListedEspnLeague[] } | Failure;

function isNeedsKey(value: unknown): boolean {
  return (value as { kind?: unknown }).kind === "needs-key";
}

const ESPN_SEEN_KEY = "ontheclock.league.espn.seen.v1";

/** The league the list opened with while the site is open, for a browser that has not picked. */
const shownFirst = new WeakMap<object, string | null>();

/** The ESPN league the pages show, as far as this browser knows without asking. */
export function espnLeagueNow(store: { getItem(key: string): string | null }): string | null {
  const kept = store.getItem(ESPN_CHOICE_KEY);
  return kept !== null && kept !== "" ? kept : (shownFirst.get(store) ?? null);
}

/** Note that ESPN leagues have been listed here for this account (issue #813): an empty
 * list after that means a read expired, which isn't "no ESPN league yet". */
export function rememberEspnLeagues(
  store: { getItem(key: string): string | null; setItem(key: string, value: string): void },
  result: LoadedLeagues,
  token: string,
): void {
  if (result.kind !== "ok" || result.leagues.length === 0) return;
  shownFirst.set(store, result.leagues[0]?.leagueId ?? null);
  keepEspnLeagues(
    store,
    result.leagues.map((l) => ({
      id: l.leagueId,
      season: l.season,
      ...(l.name ? { name: l.name } : {}),
    })),
  );
  try {
    store.setItem(ESPN_SEEN_KEY, seenMark(token));
  } catch {
    // A full or blocked store only loses the wording.
  }
}

/** Whether a league was listed for this account before (so an empty list means its read
 * expired). */
export function espnLeagueWasKnown(
  store: { getItem(key: string): string | null },
  token: string,
): boolean {
  try {
    return store.getItem(ESPN_SEEN_KEY) === seenMark(token);
  } catch {
    return false;
  }
}

export const EXPIRED_VISIT =
  "What we read from ESPN has expired. Open your league on ESPN with the extension.";
/** What a 410 from the league pages says: a read was kept and has run out (issue #997). */
export const ESPN_EXPIRED =
  "What we read of this league has expired. Open the league on ESPN in a browser with " +
  "the Handcuff extension.";

const WEEK_MS = 7 * 24 * 3600 * 1000;

/** "Last read on ESPN 9 days ago. ..." for a read more than a week old (kept for weeks
 * because the league hasn't drafted, issue #997); "" for a newer one or an unreadable time.
 * `ended`: the season of a finished league, where only the next season can be read (#1616). */
export function oldReadText(readAt: string | null, now: number, ended?: number): string {
  if (readAt === null) return "";
  const at = Date.parse(readAt);
  if (Number.isNaN(at) || now - at <= WEEK_MS) return "";
  if (ended !== undefined) {
    return `Renewed for ${ended + 1}? Open the new season on ESPN on your computer, and it is here too.`;
  }
  const days = daysBetween(at, now);
  return `Last read on ESPN ${days} days ago. Open the league on your computer to refresh it.`;
}

/** Reads of the list that are still under way, so the league bar and the open tab ask once
 * (issue #1008). Only a read in flight is shared: a later ask always reads again. */
const listReads = new WeakMap<LeagueFetch, Map<string, Promise<LoadedLeagues>>>();

/** The ESPN leagues the extension sent for this person. Never throws. */
export function loadEspnLeagues(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedLeagues> {
  let reads = listReads.get(fetchFn);
  if (reads === undefined) {
    reads = new Map();
    listReads.set(fetchFn, reads);
  }
  // Callers with another time limit keep their own read, so each gets the limit it asked for.
  const key = `${baseUrl}\u0000${token}\u0000${timeoutMs}`;
  const under = reads.get(key);
  if (under !== undefined) return under;
  const read = readEspnLeagues(fetchFn, baseUrl, token, timeoutMs);
  reads.set(key, read);
  const done = (): void => {
    if (reads.get(key) === read) reads.delete(key);
  };
  void read.then(done, done);
  return read;
}

/** A tap on Try again: ask anew, not the read that is stuck (#1007 with #1008). */
export function dropEspnListRead(fetchFn: LeagueFetch): void {
  listReads.delete(fetchFn);
  practiceReads.delete(fetchFn);
}

const practiceReads = new WeakMap<LeagueFetch, Map<string, Promise<unknown>>>();

/** The practice copies of the leagues (the draft part: name, teams, date), shared while a
 * read is under way. Anything but a list means nothing is known. Never throws. */
function loadPracticeList(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<unknown> {
  let reads = practiceReads.get(fetchFn);
  if (reads === undefined) {
    reads = new Map();
    practiceReads.set(fetchFn, reads);
  }
  const key = `${baseUrl}\u0000${token}\u0000${timeoutMs}`;
  const under = reads.get(key);
  if (under !== undefined) return under;
  const read = request<unknown>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/practice/espn-leagues",
    async (answer) => (answer.status === 200 ? answer.json() : []),
    timeoutMs,
  );
  reads.set(key, read);
  const done = (): void => {
    if (reads.get(key) === read) reads.delete(key);
  };
  void read.then(done, done);
  return read;
}

/** A practice copy of a league that has not drafted, as a row of the League page's list. */
function comingLeague(value: unknown, now: number): ListedEspnLeague | null {
  const one = (value ?? {}) as Record<string, unknown>;
  const { leagueId, name, season, teams, draftDate, readAgeSeconds } = one;
  if (typeof leagueId !== "string" || !/^\d{1,12}$/.test(leagueId)) return null;
  if (one.drafted !== false || typeof season !== "number") return null;
  const said = typeof name === "string" ? name.trim() : "";
  const age = typeof readAgeSeconds === "number" ? readAgeSeconds : 0;
  return {
    leagueId,
    name: said === "" || said === `ESPN league ${leagueId}` ? null : said,
    season,
    readAt: new Date(now - age * 1000).toISOString(),
    teams: typeof teams === "number" ? teams : null,
    drafted: false,
    draftAt: typeof draftDate === "number" ? draftDate : null,
    seasonOver: false,
    guillotine: false,
    leagueKind: null,
    pictures: {},
    slots: {},
  };
}

/** What the practice list says of each league's draft, by league id. */
function draftsIn(practice: unknown): ReadonlyMap<string, { season: number; at: number | null }> {
  const drafts = new Map<string, { season: number; at: number | null }>();
  for (const value of Array.isArray(practice) ? practice : []) {
    const { leagueId, season, draftDate } = (value ?? {}) as Record<string, unknown>;
    if (typeof leagueId !== "string") continue;
    drafts.set(leagueId, {
      season: typeof season === "number" ? season : 0,
      at: typeof draftDate === "number" ? draftDate : null,
    });
  }
  return drafts;
}

/** The two lists as one, by league id. The newer season wins; a league the weekly list has
 * keeps its row, with the draft date while it has not drafted. */
export function joinEspnLists(
  kept: readonly ListedEspnLeague[],
  practice: unknown,
  now: number,
): readonly ListedEspnLeague[] {
  const coming = new Map<string, ListedEspnLeague>();
  for (const value of Array.isArray(practice) ? practice : []) {
    const league = comingLeague(value, now);
    if (league !== null) coming.set(league.leagueId, league);
  }
  const names = namesIn(practice);
  const drafts = draftsIn(practice);
  const listed = kept.map((row) => {
    const next = coming.get(row.leagueId);
    coming.delete(row.leagueId);
    if (next !== undefined && next.season > row.season) return next;
    // The weekly list may have no name for a league (an older extension).
    const name = row.name || names.get(row.leagueId);
    const league = name === undefined || name === row.name ? row : { ...row, name };
    const draft = drafts.get(row.leagueId);
    const ahead = league.drafted === false && draft !== undefined;
    return ahead ? { ...league, draftAt: draft.at } : league;
  });
  return [...listed, ...coming.values()];
}

/** Whether the weekly list alone settles which league is shown and how it stands: the one
 * asked for (else the first) is there, drafted, and its season is on. */
function settledBy(kept: LoadedLeagues, shown: string | null): boolean {
  if (kept.kind !== "ok") return false;
  const league = shown === null ? kept.leagues[0] : kept.leagues.find((l) => l.leagueId === shown);
  return league !== undefined && league.drafted !== false && !league.seasonOver;
}

export interface ListedAsk {
  /** The league on screen: a partial answer without it is a failure. */
  readonly shown?: string | null;
  /** Only the shown league matters: the practice list is read only if the weekly one
   * doesn't settle it, so nothing waits on a second read in season. */
  readonly quick?: boolean;
}

/** Every ESPN league the League page knows: the ones with a weekly read, and the ones that
 * have sent only the draft part (ESPN has no current week before the season, #2376). One
 * list failing keeps what the other knows. Never throws. */
export async function loadListedEspn(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  { shown = null, quick = false }: ListedAsk = {},
): Promise<LoadedLeagues> {
  const weekly = loadEspnLeagues(fetchFn, baseUrl, token);
  const beside = quick ? null : loadPracticeList(fetchFn, baseUrl, token);
  const kept = await weekly;
  if (kept.kind === "needs-key" || (quick && settledBy(kept, shown))) return kept;
  const practice = await (beside ?? loadPracticeList(fetchFn, baseUrl, token));
  const leagues = joinEspnLists(kept.kind === "ok" ? kept.leagues : [], practice, Date.now());
  if (kept.kind === "ok") return { kind: "ok", leagues };
  const holds = shown === null || leagues.some((l) => l.leagueId === shown);
  return leagues.length > 0 && holds ? { kind: "ok", leagues } : kept;
}

function readEspnLeagues(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs: number,
): Promise<LoadedLeagues> {
  return request<LoadedLeagues>(
    fetchFn,
    baseUrl,
    token,
    ESPN_LEAGUES,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, ESPN_404);
      const body = await answer.json();
      return Array.isArray(body) && body.every(looksLikeKept)
        ? { kind: "ok", leagues: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

/** The names of the person's ESPN leagues, by league id. The waivers read keeps no name; the
 * copy kept for practice drafts does. Empty when it can't be read. Never throws. */
export async function loadEspnNames(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<ReadonlyMap<string, string>> {
  return namesIn(await loadPracticeList(fetchFn, baseUrl, token));
}

/** The leagues' own names in an answer of the practice list, by league id. */
function namesIn(leagues: unknown): ReadonlyMap<string, string> {
  const names = new Map<string, string>();
  for (const league of Array.isArray(leagues) ? leagues : []) {
    const { leagueId, name } = (league ?? {}) as { leagueId?: unknown; name?: unknown };
    if (typeof leagueId !== "string" || typeof name !== "string") continue;
    // A league without a name comes as "ESPN league 12345": no better than our own words.
    if (name.trim() !== "" && name !== `ESPN league ${leagueId}`) names.set(leagueId, name.trim());
  }
  return names;
}

/** What a Sleeper league says of itself: how it is played, and whether it keeps
 * players. */
export interface SleeperKind {
  readonly play: Play;
  readonly kind: Kind | null;
  /** Starting spots that take individual defenders (0: none, or not said). */
  readonly defenders: number;
  /** Trades or pickups that are off and were never made this season. */
  readonly noMoves: NoMoves;
}

/** The answer's count of defender spots. */
function defendersIn(body: unknown): number {
  const count = (body as { defenders?: unknown } | null)?.defenders;
  return typeof count === "number" && count > 0 ? count : 0;
}

/** A Sleeper league's kind; `null` when the server can't say, so a page is never hidden on a
 * failed read. Never throws. */
export async function loadSleeperKind(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<SleeperKind | null> {
  const result = await request<{ kind: "ok"; found: SleeperKind | null }>(
    fetchFn,
    baseUrl,
    token,
    formatPath(leagueId),
    async (answer) => {
      const body: unknown = await answer.json();
      if (answer.status !== 200) return { kind: "ok", found: null };
      const found = {
        play: playIn(body),
        kind: kindIn(body),
        defenders: defendersIn(body),
        noMoves: noMovesIn(body),
      };
      return { kind: "ok", found };
    },
    timeoutMs,
  );
  return result.kind === "ok" ? result.found : null;
}

function looksLikeKept(value: unknown): value is EspnLeagueKept {
  if (typeof value !== "object" || value === null) return false;
  const kept = value as Record<string, unknown>;
  return (
    typeof kept.leagueId === "string" &&
    /^\d{1,12}$/.test(kept.leagueId) &&
    typeof kept.season === "number" &&
    typeof kept.readAt === "string"
  );
}

export const SLEEPER_404 =
  "That league, or your team in it, wasn't found. Check the league link and your Sleeper username.";
export const ESPN_REOPEN =
  "This is last week's read of your league. To see this week, open the league on ESPN on " +
  "your computer (with the Handcuff extension). Once the NFL regular season is over there " +
  "are no more moves to show.";
export const ESPN_404 =
  "We haven't read this league yet. Open it on ESPN in a browser with the " + "Handcuff extension.";

/** Why the trades card has nothing for an ESPN league, and what to do. */
export const ESPN_HISTORY_404 =
  "No season history yet. Open your league on ESPN with the extension on, wait a minute, " +
  "then press Try again.";

export const UNEXPECTED = BAD_ANSWER;

async function readAnswer(answer: Answer, token: string, notFound: string): Promise<Loaded> {
  if (answer.status === 409) return staleFrom(await answer.json().catch(() => null));
  if (answer.status !== 200) return failure(answer.status, token, notFound);
  const body = await answer.json();
  if (!looksLikeAdvice(body)) return { kind: "problem", message: UNEXPECTED };
  // A server from before news alerts (mid-deploy) sends none: show none.
  const alerts = (body as { alerts?: unknown }).alerts;
  return { kind: "ok", advice: Array.isArray(alerts) ? body : { ...body, alerts: [] } };
}

/** A 409 as a calm line (with a way to look again unless there is nothing to wait for). */
export function staleFrom(json: unknown): Failure {
  const said = notReady(json);
  if (said.mode === "over") return { kind: "stale", message: said.message, over: true };
  if (said.mode === "waiting") return { kind: "stale", message: said.message, waiting: true };
  return { kind: "stale", message: said.message };
}

/** A look-back page's 409: calm before week 1 (issue #1403), else a problem saying `none`. */
export async function lookBack409(
  answer: { json(): Promise<unknown> },
  none: string,
): Promise<Failure> {
  const json: unknown = await answer.json().catch(() => null);
  const never = noMatchupsSentence(json);
  if (never !== null) return { kind: "stale", message: never };
  const said = beforeWeekOne(json, none);
  return said === null
    ? { kind: "problem", message: none }
    : { kind: "stale", message: said, waiting: true };
}

export function failure(status: number, token: string, notFound: string): Failure {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: token !== "" };
    case 404:
      return { kind: "problem", message: notFound };
    case 410:
      return { kind: "stale", message: ESPN_EXPIRED };
    case 409:
      return { kind: "problem", message: notReady(null).message };
    case 429:
      return { kind: "problem", message: TOO_MANY };
    default:
      return { kind: "problem", message: errorText(status), retry: true };
  }
}

/** Whether asking again can fix a failed read: a lost request, 429 or a server error.
 * A refused key, a missing league or a league out of season answers the same each time. */
export function canTryAgain(failed: Failure): boolean {
  if (failed.kind !== "problem") return false;
  return failed.message === LOST_REQUEST || failed.message === TOO_MANY || failed.retry === true;
}

export function looksLikeAdvice(body: unknown): body is WaiverAdvice {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    Array.isArray(value.roster) &&
    Array.isArray(value.moves) &&
    Array.isArray(value.starters) &&
    Array.isArray(value.trending)
  );
}

/** "just now", "12 min old", "3 h old", or "" when unknown. `now` in ms. */
/** What the page says about a news window the server reported ("" for none). */
export function newsWindowText(window: string | null, refreshSeconds: number | null): string {
  if (window === null || refreshSeconds === null) return "";
  const minutes = Math.max(1, Math.round(refreshSeconds / 60));
  const what = window === "game day" ? "Game day" : "Waiver run soon";
  return `${what}: injury news is checked every ${minutes} min while this page is open.`;
}

/** What to say when this week's numbers are not Sleeper's. Missing from an answer saved
 * or served before the field existed. */
export function weeklySourceText(source: string | undefined): string {
  if (source === "own") {
    return "This week's numbers are our own estimates, not Sleeper's, and they haven't been compared with Sleeper's. Kickers and defenses use their season average.";
  }
  if (source === "form") {
    return "Sleeper's weekly numbers aren't being used. This week's numbers are season averages.";
  }
  return "";
}

export function ageText(when: string | null, now: number): string {
  if (when === null) return "";
  const at = Date.parse(when);
  if (Number.isNaN(at)) return "";
  const minutes = Math.max(0, Math.round((now - at) / 60_000));
  if (minutes === 0) return "just now";
  if (minutes < 60) return `${minutes} min old`;
  const hours = Math.round(minutes / 60);
  // "1483 h old" means nothing at a glance: past two days, count days.
  if (hours < 48) return `${hours} h old`;
  return `${Math.round(hours / 24)} days old`;
}

/** The league and Sleeper username this browser used last. Its own storage key, apart
 * from the dashboard's settings, and only values that pass the same checks as typed. */
export interface LeagueChoice {
  readonly leagueId: string;
  readonly username: string;
  /** The league's name, when it came from the list (a choice saved before the list, or
   * from a pasted link, has none: it fills in the next time the list is read). */
  readonly name?: string;
}

/** The longest league name kept or shown; the server cuts the same. */
export const MAX_LEAGUE_NAME = 100;

export const SLEEPER_CHOICE_KEY = "ontheclock.league.v1";

export function loadChoice(store: { getItem(key: string): string | null }): LeagueChoice | null {
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(SLEEPER_CHOICE_KEY) ?? "null");
  } catch {
    return null;
  }
  if (typeof raw !== "object" || raw === null) return null;
  const value = raw as Record<string, unknown>;
  if (typeof value.leagueId !== "string" || typeof value.username !== "string") return null;
  const leagueId = leagueIdFromInput(value.leagueId);
  if (leagueId !== value.leagueId || !validUsername(value.username)) return null;
  const name = typeof value.name === "string" ? value.name.trim().slice(0, MAX_LEAGUE_NAME) : "";
  return name === ""
    ? { leagueId, username: value.username }
    : { leagueId, username: value.username, name };
}

export function saveChoice(
  store: { setItem(key: string, value: string): void },
  choice: LeagueChoice,
): void {
  store.setItem(SLEEPER_CHOICE_KEY, JSON.stringify(choice));
}

export type Platform = "sleeper" | "espn" | "yahoo";
/** The ESPN league picked last (the League and scouting pages share it). */
export const ESPN_CHOICE_KEY = "ontheclock.league.espn.v1";
export const PLATFORM_KEY = "ontheclock.league.platform.v1";

export function loadPlatform(store: { getItem(key: string): string | null }): Platform {
  const kept = store.getItem(PLATFORM_KEY);
  return kept === "espn" || kept === "yahoo" ? kept : "sleeper";
}

/** Whether this browser was ever told which site the league is on. */
export function hasPlatform(store: { getItem(key: string): string | null }): boolean {
  return store.getItem(PLATFORM_KEY) !== null;
}

/** The Sleeper username typed in the chooser, kept so a trip away to sign in loses nothing. */
export const TYPED_USER_KEY = "ontheclock.league.sleeperUser";

export function savePlatform(
  store: { setItem(key: string, value: string): void },
  platform: Platform,
): void {
  store.setItem(PLATFORM_KEY, platform);
}

/** `?user=` for a Sleeper read that says which team is the person's. */
export function mineQuery(platform: Platform, username: string | undefined): string {
  return platform === "sleeper" && username !== undefined && validUsername(username)
    ? `?user=${encodeURIComponent(username)}`
    : "";
}

/** The Sleeper username this browser chose the league with, if it is this league. */
export function usernameFor(
  store: { getItem(key: string): string | null },
  leagueId: string,
): string | undefined {
  const choice = loadChoice(store);
  return choice?.leagueId === leagueId ? choice.username : undefined;
}

export type LoadedCard =
  { readonly kind: "ok"; readonly card: TransactionCard } | Exclude<Loaded, { kind: "ok" }>;

/** The season's trades and pickups, graded. Sleeper: read by the server; ESPN: as the
 * server kept it from the extension's last read. Never throws. */
export function loadTransactions(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  /** A Sleeper username: the answer then says which team is theirs (`mine`). */
  username?: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedCard> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/transactions${mineQuery(platform, username)}`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  return request<LoadedCard>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No week of this league has been played yet.");
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = await answer.json();
      return looksLikeCard(body)
        ? { kind: "ok", card: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

export function looksLikeCard(body: unknown): body is TransactionCard {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.moves) &&
    Array.isArray(value.teams) &&
    typeof value.weeksGraded === "number"
  );
}

export type LoadedRivalries =
  { readonly kind: "ok"; readonly rivalries: RivalriesOut } | Exclude<Loaded, { kind: "ok" }>;

/** Head-to-head records of a league. Sleeper: read by the server; ESPN: as the server
 * kept it from the extension's last read. Never throws. */
export function loadRivalries(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  username?: string,
): Promise<LoadedRivalries> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/rivalries${mineQuery(platform, username)}`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_RIVALRIES_404;
  return request<LoadedRivalries>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No game of this league has been played yet.");
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = await answer.json();
      return looksLikeRivalries(body)
        ? { kind: "ok", rivalries: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

const ESPN_RIVALRIES_404 =
  "No games from ESPN yet. The extension sends them after it reads your league on ESPN: " +
  "open any page of the league while signed in to ESPN, give it a minute, then press Try again.";

export function looksLikeRivalries(body: unknown): body is RivalriesOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.teams) &&
    Array.isArray(value.pairs) &&
    Array.isArray(value.closest) &&
    Array.isArray(value.blowouts) &&
    typeof value.games === "number" &&
    typeof value.seasons === "number" &&
    typeof value.leftOut === "number"
  );
}

/** The status of a Yahoo page while the person's Yahoo account isn't connected, or no
 * longer lets us read it (`backend/src/ontheclock/api/yahoo_season.py`). */
export const CONNECT_YAHOO = 424;

/** Its words: one of the two sentences the server has for it, never anything else. */
export function connectYahoo(json: unknown): { kind: "problem"; message: string } {
  const said = (json as { detail?: unknown } | null)?.detail;
  return { kind: "problem", message: said === YAHOO_AGAIN ? YAHOO_AGAIN : YAHOO_FIRST };
}

/** Whether a 503 is Yahoo's doing: the server's sentence then starts with its name. */
export function yahooIsDown(status: number, json: unknown): boolean {
  const said = (json as { detail?: unknown } | null)?.detail;
  return status === 503 && typeof said === "string" && said.startsWith("Yahoo ");
}

export const YAHOO_404 =
  "That league wasn't found for your Yahoo account. Choose your league again.";

/** What a page says when its league isn't there: `espn` differs from page to page. */
export function notFoundText(platform: Platform, espn: string): string {
  if (platform === "yahoo") return YAHOO_404;
  return platform === "sleeper" ? SLEEPER_404 : espn;
}

/** A Yahoo league's advice, read by the server with the person's own Yahoo connection. */
export function loadYahooAdvice(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  refresh = false,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded> {
  const path =
    `/api/v1/yahoo/leagues/${encodeURIComponent(leagueId)}/waivers` +
    (refresh ? "?refresh=true" : "");
  return request(fetchFn, baseUrl, token, path, (a, t) => readAnswer(a, t, YAHOO_404), timeoutMs);
}

/** The advice of the league a tab shows, wherever that league is. */
export function loadLeagueAdvice(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  league: {
    readonly platform: Platform;
    readonly leagueId: string;
    readonly username: string | null;
  },
  refresh = false,
): Promise<Loaded> {
  const { platform, leagueId, username } = league;
  if (platform === "yahoo") return loadYahooAdvice(fetchFn, baseUrl, token, leagueId, refresh);
  return platform === "espn" || username === null
    ? loadEspnAdvice(fetchFn, baseUrl, token, leagueId)
    : loadAdvice(fetchFn, baseUrl, token, leagueId, username, LOAD_TIMEOUT_MS, refresh);
}

export type LoadedYahooLeagues =
  { readonly kind: "ok"; readonly leagues: readonly YahooLeagueListed[] } | Failure;

/** The football leagues of the connected Yahoo account. Never throws. */
export function loadYahooLeagues(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedYahooLeagues> {
  return request<LoadedYahooLeagues>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/yahoo/leagues",
    async (answer, sent) => {
      if (answer.status === 502 || answer.status === 503) {
        return { kind: "problem", message: YAHOO_DOWN };
      }
      if (answer.status !== 200) return failure(answer.status, sent, YAHOO_OFF);
      const body = await answer.json();
      return Array.isArray(body) && body.every(looksLikeYahooLeague)
        ? { kind: "ok", leagues: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

export type LoadedYahooSetup = { readonly kind: "ok"; readonly setup: YahooSetupOut } | Failure;

/** A Yahoo league's facts for the draft prep pages. Never throws. */
export function loadYahooSetup(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedYahooSetup> {
  return request<LoadedYahooSetup>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/yahoo/leagues/${encodeURIComponent(leagueId)}/setup`,
    async (answer, sent) => {
      if (answer.status === CONNECT_YAHOO) {
        return connectYahoo(await answer.json().catch(() => null));
      }
      if (answer.status === 502 || answer.status === 503) {
        return { kind: "problem", message: YAHOO_DOWN };
      }
      if (answer.status !== 200) return failure(answer.status, sent, YAHOO_404);
      const body = (await answer.json()) as Partial<YahooSetupOut> | null;
      return typeof body?.league?.teams === "number" && Array.isArray(body.unread)
        ? { kind: "ok", setup: body as YahooSetupOut }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

/** What our numbers leave out of a Yahoo league. */
export interface YahooNotes {
  /** The league's name, for a device that was only told its number. "" when not said. */
  readonly name: string;
  /** Rostered players nobody we know matches, by Yahoo's name for them. */
  readonly unmatched: readonly string[];
  /** How many of its scoring rules our numbers don't have. */
  readonly scoringNotRead: number;
}

/** `null` when the server can't say. Never throws. */
export async function loadYahooNotes(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<YahooNotes | null> {
  const got = await request<{ kind: "ok"; notes: YahooNotes | null }>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/yahoo/leagues/${encodeURIComponent(leagueId)}/format`,
    async (answer) => {
      if (answer.status !== 200) return { kind: "ok", notes: null };
      const body = (await answer.json()) as Record<string, unknown> | null;
      const names = Array.isArray(body?.unmatched) ? body.unmatched : [];
      const rules = body?.scoringNotRead;
      return {
        kind: "ok",
        notes: {
          name: typeof body?.name === "string" ? body.name.trim() : "",
          unmatched: names.filter((name): name is string => typeof name === "string"),
          scoringNotRead: typeof rules === "number" && rules > 0 ? rules : 0,
        },
      };
    },
    timeoutMs,
  );
  return got.kind === "ok" ? got.notes : null;
}

export const YAHOO_OFF = "Yahoo leagues aren't available here yet.";

function looksLikeYahooLeague(value: unknown): value is YahooLeagueListed {
  if (typeof value !== "object" || value === null) return false;
  const league = value as Record<string, unknown>;
  return (
    typeof league.leagueId === "string" &&
    YAHOO_LEAGUE.test(league.leagueId) &&
    typeof league.name === "string"
  );
}

/** Whether the account behind an access key may use Yahoo leagues. Someone signed in with
 * Google is told by the page's one account check instead (`site/account-probe.ts`). */
export async function yahooForKey(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<boolean> {
  const got = await request<{ kind: "ok"; on: boolean }>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/yahoo/account",
    async (answer) => {
      const body =
        answer.status === 200 ? ((await answer.json()) as { available?: unknown }) : null;
      return { kind: "ok", on: body?.available === true };
    },
    LOAD_TIMEOUT_MS,
  );
  return got.kind === "ok" && got.on;
}
