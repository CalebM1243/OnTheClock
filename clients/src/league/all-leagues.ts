/**
 * Every league of the person at once (issue #1348): which leagues they are in, what one
 * league needs this week, and the order they are shown in. Each league is asked what its
 * own This week page asks, and its jobs come from the same functions (this-week.ts), so a
 * card here never says something else than the league's own page. No browser globals here.
 */
import { YAHOO_AGAIN, YAHOO_FIRST } from "../site/problem-words";
import type { LastWeek } from "./last-week";
import { askLastWeek } from "./news-day";
import { outOf } from "./guillotine-week";
import { loadLineup, type LoadedLineup } from "./lineup-load";
import {
  loadAdvice,
  loadEspnAdvice,
  loadEspnLeagues,
  loadUserLeagues,
  loadYahooAdvice,
  loadYahooLeagues,
  YAHOO_DOWN,
  LOAD_TIMEOUT_MS,
  request,
  TOO_MANY,
  type Failure,
  type LeagueFetch,
  type Loaded,
  type Platform,
} from "./load";
import { dueFirst, dueOf, nothingToDo, workOut, type Job, type Work } from "./this-week";

/** At most this many leagues are read by themselves; the rest wait for a tap. */
export const MAX_READ = 10;
/** An answer this new is shown again without asking. */
export const KEEP_MS = 5 * 60_000;
/** How long to leave the server alone after "too many tries". */
export const BUSY_MS = 60_000;

/** One league of the person, before anything of its week is read. */
export interface MyLeague {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly name: string;
  /** Sleeper: last year's league this one was renewed from. */
  readonly renewedFrom?: string | null;
  /** How many teams play in it, where the site says. */
  readonly teams: number | null;
  /** Sleeper: whose team it is. */
  readonly username: string | null;
  /** Its draft is still to come; `draftAt` (ms) when a date is set. */
  readonly undrafted: boolean;
  readonly draftAt: number | null;
  /** Sleeper: its draft, and whether the site says it is running (OtherDraft.tsx). */
  readonly draftId?: string | null;
  readonly onNow?: boolean;
  readonly over: boolean;
  /** ESPN: when the league was last read there. */
  readonly readAt: string | null;
  /** Sleeper: a league of last season that hasn't been renewed. */
  readonly lastSeason?: boolean;
  readonly season?: string | null;
  /** ESPN: the season of a finished league. */
  readonly ended?: number | undefined;
}

/** Yahoo numbers its leagues season by season: the last nine digits are the league's own. */
const yahooGame = (leagueId: string): number => Number(leagueId.slice(0, -9));

/** The league of a later season that `league` was renewed as is among `all`. Sleeper says
 * which league one was renewed from; Yahoo doesn't, so there the same name in a later season
 * counts. An ESPN league keeps its number. */
export const renewedIn = (
  league: Pick<MyLeague, "platform" | "leagueId" | "name">,
  all: readonly MyLeague[],
): boolean =>
  all.some((other) => {
    if (other.platform !== league.platform) return false;
    if (league.platform !== "yahoo") return other.renewedFrom === league.leagueId;
    return other.name === league.name && yahooGame(other.leagueId) > yahooGame(league.leagueId);
  });

export const leagueKey = (league: MyLeague): string => `${league.platform}:${league.leagueId}`;

export interface MyLeagues {
  readonly leagues: readonly MyLeague[];
  /** The sites whose list couldn't be read. */
  readonly failed: readonly Platform[];
  readonly needsKey: Extract<Failure, { kind: "needs-key" }> | null;
  /** Yahoo ended the permission it gave: its leagues can't be listed until connected again. */
  readonly yahooEnded?: boolean;
}

/** Whether Yahoo is asked for its leagues. "off": the server has Yahoo switched off for this
 * person, as far as this browser knows, so nothing is asked. "on": the server says they may
 * use it. "used": this browser has had a Yahoo league, so a list that fails is said. */
export type YahooAsk = "off" | "on" | "used";

interface Server {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
}

interface EspnMore {
  readonly name: string | null;
  readonly draftAt: number | null;
}

/** Name and draft date from the copy kept for practice drafts, by league. */
async function espnMore(at: Server): Promise<ReadonlyMap<string, EspnMore>> {
  const found = await request<unknown>(
    at.fetch,
    at.serverUrl,
    at.token,
    "/api/v1/practice/espn-leagues",
    async (answer) => (answer.status === 200 ? answer.json() : []),
    LOAD_TIMEOUT_MS,
  );
  const more = new Map<string, EspnMore>();
  for (const one of Array.isArray(found) ? found : []) {
    const { leagueId, name, draftDate } = (one ?? {}) as Record<string, unknown>;
    if (typeof leagueId !== "string") continue;
    const said = typeof name === "string" ? name.trim() : "";
    more.set(leagueId, {
      name: said === "" || said === `ESPN league ${leagueId}` ? null : said,
      draftAt: typeof draftDate === "number" ? draftDate : null,
    });
  }
  return more;
}

async function espnLeagues(at: Server): Promise<MyLeagues> {
  const kept = await loadEspnLeagues(at.fetch, at.serverUrl, at.token);
  if (kept.kind === "needs-key") return { leagues: [], failed: [], needsKey: kept };
  if (kept.kind !== "ok") return { leagues: [], failed: ["espn"], needsKey: null };
  const more = kept.leagues.length > 0 ? await espnMore(at) : new Map<string, EspnMore>();
  const leagues = kept.leagues.map((l) => ({
    platform: "espn" as const,
    leagueId: l.leagueId,
    // The list itself names a league the practice copy no longer has.
    name: l.name ?? more.get(l.leagueId)?.name ?? (l.name || `ESPN league ${l.leagueId}`),
    teams: l.teams ?? null,
    username: null,
    undrafted: l.drafted === false,
    draftAt: more.get(l.leagueId)?.draftAt ?? null,
    over: l.seasonOver,
    ended: l.seasonOver ? l.season : undefined,
    readAt: l.readAt,
  }));
  return { leagues, failed: [], needsKey: null };
}

async function sleeperLeagues(at: Server, username: string | null): Promise<MyLeagues> {
  if (username === null || username === "") return { leagues: [], failed: [], needsKey: null };
  // With last season's too: renewing one league must not take the others off the list.
  const found = await loadUserLeagues(
    at.fetch,
    at.serverUrl,
    at.token,
    username,
    LOAD_TIMEOUT_MS,
    true,
  );
  if (found.kind === "needs-key") return { leagues: [], failed: [], needsKey: found };
  if (found.kind !== "ok") return { leagues: [], failed: ["sleeper"], needsKey: null };
  const leagues = found.leagues.map((l) => ({
    platform: "sleeper" as const,
    leagueId: l.leagueId,
    name: l.name,
    teams: l.teams,
    username,
    undrafted: !l.lastSeason && (l.status === "pre_draft" || l.status === "drafting"),
    // `??`: a server from before this field sends nothing.
    draftAt: l.draftStart ?? null,
    draftId: l.draftId ?? null,
    onNow: l.status === "drafting",
    renewedFrom: l.previousLeagueId ?? null,
    lastSeason: l.lastSeason,
    season: l.season,
    // Last season's is finished, whatever Sleeper left its status at.
    over: l.lastSeason || l.status === "complete",
    readAt: null,
  }));
  return { leagues, failed: [], needsKey: null };
}

interface YahooList {
  readonly leagues: readonly MyLeague[];
  readonly failed: readonly Platform[];
  readonly ended: boolean;
}

/** The connected Yahoo account's leagues. Most people have none: a person who never
 * connected gets an empty list and no word of Yahoo. A failure is said only when Yahoo
 * itself didn't answer, or this browser has used Yahoo. */
async function yahooLeagues(at: Server, ask: YahooAsk): Promise<YahooList> {
  const none: YahooList = { leagues: [], failed: [], ended: false };
  if (ask === "off") return none;
  const found = await loadYahooLeagues(at.fetch, at.serverUrl, at.token);
  if (found.kind !== "ok") {
    const message = found.kind === "problem" ? found.message : "";
    if (message === YAHOO_AGAIN) return { ...none, ended: true };
    const lost = message === YAHOO_DOWN || (ask === "used" && message !== YAHOO_FIRST);
    return lost && found.kind === "problem" ? { ...none, failed: ["yahoo"] } : none;
  }
  const leagues = found.leagues.map((l) => ({
    platform: "yahoo" as const,
    leagueId: l.leagueId,
    name: l.name,
    teams: l.teams,
    season: l.season ?? null,
    username: null,
    undrafted: l.status === "pre_draft" || l.status === "drafting",
    draftAt: null,
    onNow: l.status === "drafting",
    over: l.status === "complete",
    readAt: null,
  }));
  return { ...none, leagues };
}

/** Every site's list. One that fails leaves the others' leagues in place. Yahoo is asked
 * only where `yahoo` says so (see `YahooAsk`). Never throws. */
export async function loadMyLeagues(
  at: Server,
  username: string | null,
  yahoo: YahooAsk = "off",
): Promise<MyLeagues> {
  const [sleeper, espn, theirs] = await Promise.all([
    sleeperLeagues(at, username),
    espnLeagues(at),
    yahooLeagues(at, yahoo),
  ]);
  return {
    leagues: [...sleeper.leagues, ...espn.leagues, ...theirs.leagues],
    failed: [...sleeper.failed, ...espn.failed, ...theirs.failed],
    needsKey: sleeper.needsKey ?? espn.needsKey,
    // Left out where Yahoo isn't asked: the list is what it was before Yahoo.
    ...(theirs.ended ? { yahooEnded: true } : {}),
  };
}

/** A new list, with the leagues known a moment ago of each site that couldn't be read now:
 * a busy Sleeper takes no card off the page. */
export function withKnown(found: MyLeagues, known: MyLeagues | null): MyLeagues {
  const lost = (known?.leagues ?? []).filter((l) => found.failed.includes(l.platform));
  return lost.length === 0 ? found : { ...found, leagues: [...found.leagues, ...lost] };
}

/** What a league's two answers come to. */
export type LeagueWeek =
  | {
      readonly kind: "ok";
      readonly work: Work;
      /** How last week ended, while that is news (read after the rest): `null` once there
       * is nothing to say. */
      readonly last?: LastWeek | null | undefined;
      /** The part that didn't load, if one is missing. */
      readonly missing: "lineup" | "waiver moves" | null;
    }
  /** Nothing to act on: last week's ESPN read, or a season that hasn't begun. */
  | { readonly kind: "quiet"; readonly message: string }
  | { readonly kind: "over" }
  /** Too many tries: asked again by itself in a minute. */
  | { readonly kind: "busy" }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

const isBusy = (one: LoadedLineup | Loaded): boolean =>
  one.kind === "problem" && one.message === TOO_MANY;

export function weekFrom(lineup: LoadedLineup, advice: Loaded, site?: Platform): LeagueWeek {
  if (isBusy(lineup) || isBusy(advice)) return { kind: "busy" };
  for (const one of [lineup, advice]) {
    // Not connected to Yahoo any more: trying again changes nothing.
    if (one.kind === "problem" && (one.message === YAHOO_AGAIN || one.message === YAHOO_FIRST)) {
      return { kind: "quiet", message: one.message };
    }
    if (one.kind === "needs-key") return one;
    if (one.kind === "stale") {
      return one.over === true ? { kind: "over" } : { kind: "quiet", message: one.message };
    }
  }
  if (lineup.kind === "problem" && advice.kind === "problem") return lineup;
  return {
    kind: "ok",
    work: workOut(lineup, advice, site),
    missing: lineup.kind !== "ok" ? "lineup" : advice.kind !== "ok" ? "waiver moves" : null,
  };
}

/** One league's week, asked as its own This week page asks. Never throws. */
export async function loadWeek(at: Server, league: MyLeague): Promise<LeagueWeek> {
  const { fetch, serverUrl, token } = at;
  const { platform, leagueId, username } = league;
  const advise = (): Promise<Loaded> => {
    if (platform === "yahoo") return loadYahooAdvice(fetch, serverUrl, token, leagueId);
    return platform === "espn" || username === null
      ? loadEspnAdvice(fetch, serverUrl, token, leagueId)
      : loadAdvice(fetch, serverUrl, token, leagueId, username);
  };
  const [lineup, advice] = await Promise.all([
    loadLineup(fetch, serverUrl, token, platform, leagueId, username),
    advise(),
  ]);
  return weekFrom(lineup, advice, platform);
}

/** The league's card with how last week ended, once that is read; else as it was. */
export async function withLastWeek(
  at: Server,
  league: MyLeague,
  week: LeagueWeek,
  now: () => number,
): Promise<LeagueWeek> {
  if (week.kind !== "ok") return week;
  const { platform, leagueId, username } = league;
  const last = await askLastWeek(
    { ...at, platform, leagueId, username: platform === "sleeper" ? (username ?? "") : "" },
    now,
  );
  return { ...week, last };
}

/** A league's jobs, in the order its own page lists them. */
export const jobsOf = (work: Work): readonly Job[] => [
  ...work.ir,
  ...work.jobs,
  ...(work.picked?.pickups ?? []),
];

/** Nothing is left to do there, by the advice or by what is marked done. */
const quiet = (work: Work): boolean => allSet(work) || allMarked(work);

/** Leagues with something to do first, the one with the job due first on top; then the ones
 * not known yet or unreadable, the ones that are set, and those that haven't drafted. */
function place(league: MyLeague, week: LeagueWeek | null, now: number): readonly [number, number] {
  if (league.undrafted) return [3, league.draftAt ?? Infinity];
  if (week?.kind !== "ok") return [1, 0];
  const { work } = week;
  // Knocked out: under every league still being played.
  if (work.mine?.knockedOut || outOf(work.theirs?.guillotine)) return [2.5, 0];
  // A locked lineup comes before everything that only locks at a kickoff.
  if (work.over && !work.over.pickupsOnly) return [0, -Infinity];
  if (work.count > 0 || work.over) {
    const job = dueFirst(jobsOf(work), now);
    return [0, job === undefined ? Infinity : dueOf(job, now)];
  }
  return [quiet(work) ? 2 : 1, 0];
}

export function inOrder(
  leagues: readonly MyLeague[],
  weekOf: (league: MyLeague) => LeagueWeek | null,
  now = Date.now(),
): readonly MyLeague[] {
  return leagues
    .map((league, i) => ({ league, i, at: place(league, weekOf(league), now) }))
    .sort((a, b) => a.at[0] - b.at[0] || compare(a.at[1], b.at[1]) || a.i - b.i)
    .map((one) => one.league);
}

/** Infinity - Infinity is not a number, so times are compared, not subtracted. */
const compare = (a: number, b: number): number => (a === b ? 0 : a < b ? -1 : 1);

type Listed = Pick<Work, "mine" | "theirs" | "count" | "done">;

/** "All set" is said only where the league's own page says "Nothing to do right now". */
export const allSet = (work: Listed): boolean =>
  work.done.length === 0 && nothingToDo(work.mine, work.theirs, work.count);

/** Everything there was to do is marked done. */
export const allMarked = (work: Listed): boolean =>
  work.done.length > 0 && nothingToDo(work.mine, work.theirs, work.count);
