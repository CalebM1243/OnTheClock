/**
 * The League page's list of ESPN leagues: the weekly reads joined with the practice copies,
 * which hold the draft part (name, teams, date). ESPN has no current week before the season,
 * so a league can have only that part (issue #2376). Only the League page loads this.
 */
import {
  dropEspnListRead,
  loadEspnLeagues,
  LOAD_TIMEOUT_MS,
  request,
  type LeagueFetch,
  type ListedEspnLeague,
  type LoadedLeagues,
} from "./load";

/** A tap on Try again: ask anew for both lists. */
export function dropListedRead(fetchFn: LeagueFetch): void {
  dropEspnListRead(fetchFn);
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

/** As long as the server keeps a weekly read. Both parts are sent by one visit, so a
 * drafted league with a newer copy than this and no weekly read had no week to send. */
const WEEK_KEPT_S = 7 * 24 * 3600;

/** What a practice copy says of the draft. */
function draftOf(
  one: Record<string, unknown>,
): Pick<ListedEspnLeague, "draftAt" | "draftSlot" | "draftType"> {
  const { draftDate, draftSlot, draftType } = one;
  return {
    draftAt: typeof draftDate === "number" ? draftDate : null,
    ...(typeof draftSlot === "number" || draftSlot === null ? { draftSlot } : {}),
    ...(typeof draftType === "string" ? { draftType } : {}),
  };
}

/** A keeper league, as the practice list says it, with how many it lists as kept. */
function keeping(kept: unknown): Pick<ListedEspnLeague, "leagueKind" | "kept"> {
  const ids = (Array.isArray(kept) ? kept : []).map((one) => {
    const id = (one as { playerId?: unknown }).playerId;
    return typeof id === "string" ? id : "";
  });
  return { leagueKind: "keeper", ...(ids.length === 0 ? {} : { kept: ids }) };
}

/** A practice copy of a league with no weekly read, as a row of the League page's list: one
 * that has not drafted, or has and was read lately. */
function comingLeague(value: unknown, now: number): ListedEspnLeague | null {
  const one = (value ?? {}) as Record<string, unknown>;
  const { leagueId, name, season, teams, readAgeSeconds } = one;
  if (typeof leagueId !== "string" || !/^\d{1,12}$/.test(leagueId)) return null;
  const age = typeof readAgeSeconds === "number" ? readAgeSeconds : 0;
  if (typeof season !== "number") return null;
  const noWeek = one.drafted === true && age < WEEK_KEPT_S;
  if (one.drafted !== false && !noWeek) return null;
  const said = typeof name === "string" ? name.trim() : "";
  return {
    leagueId,
    name: said === "" || said === `ESPN league ${leagueId}` ? null : said,
    season,
    readAt: new Date(now - age * 1000).toISOString(),
    teams: typeof teams === "number" ? teams : null,
    drafted: noWeek,
    ...(noWeek ? { noWeek } : {}),
    ...draftOf(one),
    seasonOver: false,
    guillotine: false,
    ...(one.keeperLeague === true ? keeping(one.kept) : { leagueKind: null }),
    pictures: {},
    slots: {},
  };
}

/** What the practice list says of each league's draft, by league id. */
function draftsIn(practice: unknown): ReadonlyMap<string, Record<string, unknown>> {
  const drafts = new Map<string, Record<string, unknown>>();
  for (const value of Array.isArray(practice) ? practice : []) {
    const one = (value ?? {}) as Record<string, unknown>;
    if (typeof one.leagueId === "string") drafts.set(one.leagueId, one);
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
    return ahead ? { ...league, ...draftOf(draft) } : league;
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
