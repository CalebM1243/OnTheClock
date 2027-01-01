/**
 * ESPN league pages for the waiver helper (docs/WAIVERS.md).
 *
 * `LeagueReader` runs in the content script of an ESPN football page that is not a
 * draft room. With the person's own ESPN login (the page's cookies, as ESPN's own app
 * uses them) it reads the league and this week's free agents, finds which team is the
 * person's (by the account id in the page's SWID cookie, which never leaves the page),
 * trims both into a snapshot (`core/espn-waivers.ts`) and hands it to the worker. It
 * reads again every {@link REFRESH_MS} while the page stays open, and soon after the
 * page moves to another league.
 *
 * It also sends the league's settings and teams (`POST .../practice`), so the
 * dashboard's practice drafts can be held in it.
 *
 * `sendSnapshot` runs in the worker, where the server's address and the token are:
 * it posts the snapshot to `POST /api/v1/espn/leagues/{league}/waivers`.
 *
 * Read-only on ESPN: nothing here writes to ESPN or to the page.
 */
import { hostAnswered, SERVER_OFF_RESULT } from "../core/host-answer";
import {
  draftOf,
  draftUrl,
  historySnapshot,
  parseTransactions,
  parseGames,
  parseBracket,
  parsePairings,
  rosterUrl,
  scheduleUrl,
  teamWeeks,
  activityUrl,
  ACTIVITY_FILTER,
  parseActivity,
  transactionsUrl,
  type HistorySnapshot,
} from "../core/espn-history";
import { leagueForServer, webDigest, type Digest, type Json } from "../core/espn";
import {
  rivalryPastSeasons,
  rivalrySnapshot,
  seasonGamesUrl,
  type RivalrySnapshot,
} from "../core/espn-rivalry";
import {
  currentPeriod,
  draftedOf,
  finalPeriod,
  FREE_AGENTS_FALLBACK,
  freeAgentsRequest,
  leaguePageFromUrl,
  leagueViewsUrl,
  ownTeam,
  waiverSnapshot,
  type LeaguePage,
  type WaiverSnapshot,
} from "../core/espn-waivers";
import { classifySend, retryable, type NoteKind } from "./espn-league-note";
import { readScouting, type ScoutingSnapshot } from "./espn-scouting";

export const LEAGUE_MESSAGE = "ontheclock-espn-waivers";
/** What the worker says when the server took a waivers snapshot. */
export const WAIVERS_SENT = "waivers: sent this league to Handcuff";
/** How a read ended, for the background reader: what to do about the league next. */
export type ReadKind =
  | "sent" // the server took the snapshot
  | "auth" // ESPN answered 401 or 403: signed out, or not this account's league
  | "gone" // ESPN has no such league (404 or 410)
  | "team-gone" // the remembered team is not in the league any more
  | "season-over" // the league's last scoring period is past (its history was read once)
  | "failed"; // anything else: try again later
export const REFRESH_MS = 30 * 60_000;
export const CHECK_MS = 60_000;
export const READ_TIMEOUT_MS = 20_000;
/** The season's history changes slowly: read again after this long. */
/** What the worker says when the server took a history. */
/** The server has a newer season of this league than the page's (#1267). */
export const WAIVERS_LAST_SEASON = "waivers: this is last season's page";
export const HISTORY_SENT = "history: sent this league to Handcuff";
export const HISTORY_REFRESH_MS = 6 * 3_600_000;
/** What the worker says when the server took the league's past drafts. */
export const SCOUTING_SENT = "scouting: sent this league's past drafts to Handcuff";
/** What the worker says when the server took a league's games for the Rivalries tab. */
export const RIVALRIES_SENT = "rivalries: sent this league's games to Handcuff";

/** The league as practice drafts take it: its settings and teams (no account ids). */
export interface PracticeSnapshot {
  readonly season: number;
  readonly teamId: number;
  readonly league: Json;
}

export interface SnapshotMessage {
  readonly kind: typeof LEAGUE_MESSAGE;
  readonly leagueId: string;
  readonly snapshot:
    WaiverSnapshot | HistorySnapshot | RivalrySnapshot | PracticeSnapshot | ScoutingSnapshot;
  /** Where the server gets it: the waiver helper (default), the report card, the
   * Rivalries tab, practice drafts or the scouting report. */
  readonly route?: "waivers" | "transactions" | "rivalries" | "practice" | "scouting";
  /** The first of the page's reads of this league to get through since it loaded or moved
   * to it: a person opened it (a later send from the same open page is not a new visit).
   * Only on the waivers send. */
  readonly visit?: true;
}

/** What the worker says when the server took a league for practice drafts. */
export const PRACTICE_SENT = "practice: sent this league to Handcuff";

export type ReaderFetch = (
  url: string,
  init: { credentials: "include"; headers: Record<string, string>; signal: AbortSignal },
) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;

export interface ReaderDeps {
  readonly href: () => string;
  /** The page's cookies as `document.cookie` gives them (only SWID is read). */
  readonly cookies: () => string;
  readonly fetch: ReaderFetch;
  readonly send: (message: SnapshotMessage) => Promise<string>;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
  readonly clearTimeout: (handle: unknown) => void;
  readonly setInterval: (callback: () => void, ms: number) => unknown;
  readonly now: () => number;
  readonly log?: (text: string) => void;
  readonly today?: () => Date;
  /** Also read the season's history for the report card and the league's past drafts
   * for the scouting report (the page turns it on). */
  readonly history?: boolean;
  /** SHA-256 for owner keys (default: `crypto.subtle`). */
  readonly digest?: Digest;
  /** The person's team in the league, already known from an earlier visit. The
   * background reader (`espn-background.ts`) passes it: it has no page, so no SWID to
   * look the team up by. The reader then also stops at a league whose season is over. */
  readonly knownTeam?: number;
  /** How a read of the page's league ended, in the person's terms (the note on the
   * page). Not called for a read that has nothing to say. */
  readonly onNote?: (
    note: NoteKind | null,
    page: LeaguePage,
    /** ESPN's word on whether the league has drafted: null when it doesn't say. */
    drafted: boolean | null,
  ) => void;
}

/** How one {@link LeagueReader.readNow} ended. */
export interface ReadReport {
  readonly kind: ReadKind;
  readonly text: string;
  /** The server took the season's history (the report card, rivalries, past drafts). */
  readonly historySent: boolean;
  /** A finished league whose final was not read now because this wake may not read a
   * history (the reader was not asked for one): nothing was sent and nothing failed. */
  readonly deferred?: true;
  /** The league has not drafted yet, or no team has a player. */
  readonly empty?: true;
}

/** ESPN's account id from the page's cookies (`SWID={GUID}`), or null. */
export function accountId(cookies: string): string | null {
  for (const part of cookies.split(";")) {
    const [name, ...rest] = part.trim().split("=");
    if (name !== "SWID") continue;
    let value = rest.join("=");
    try {
      value = decodeURIComponent(value);
    } catch {
      return null;
    }
    return /^\{[0-9A-Fa-f-]{36}\}$/.test(value) ? value : null;
  }
  return null;
}

/** `team` if it is one of the league's teams, else null. */
function hasTeam(league: unknown, team: number): number | null {
  const teams = (league as { teams?: unknown } | null)?.teams;
  if (!Array.isArray(teams)) return null;
  const found = teams.slice(0, 64).some((entry) => (entry as { id?: unknown } | null)?.id === team);
  return found ? team : null;
}

/** Whether the server took the waivers read (it may have a newer season's). */
function arrived(result: string): boolean {
  return result === WAIVERS_SENT || result === WAIVERS_LAST_SEASON;
}

/** What "read lately" is about: a league's page for one season. */
function keyOf(page: LeaguePage): string {
  return `${page.leagueId}/${page.season}`;
}

export class LeagueReader {
  private last: { key: string; at: number } | null = null;
  /** The league and season whose visit (this page showing it) the server hasn't had yet. */
  private visiting: string | null = null;
  private history: { key: string; at: number; snapshot: HistorySnapshot } | null = null;
  private scouted: { key: string; at: number; snapshot: ScoutingSnapshot } | null = null;
  private rivalries: { key: string; at: number; snapshot: RivalrySnapshot } | null = null;
  private busy = false;
  /** How the last read ended for the note on the page, and whether the person signed in
   * while it was running. */
  private note: NoteKind | null = null;
  /** Whether the league has drafted, as the last read of it said (null: not known). */
  private drafted: boolean | null = null;
  /** The last read found no rosters to show (see `ReadReport.empty`). */
  private empty = false;
  private signedInMeanwhile = false;
  private noteSent = false;
  /** How the last read ended, and the status of the last ESPN request that failed
   * (0: no answer at all). */
  private kind: ReadKind = "failed";
  private finalDeferred = false;
  private failedStatus = 0;
  /** What happened on the last read, for the tests and the console. */
  outcome = "";
  historyOutcome = "";
  scoutingOutcome = "";
  rivalriesOutcome = "";
  practiceOutcome = "";
  /** The waivers result was already logged (before the history read began). */
  private loggedEarly = false;

  constructor(private readonly deps: ReaderDeps) {}

  start(): void {
    void this.check();
    this.deps.setInterval(() => void this.check(), CHECK_MS);
  }

  /** Read the league if the page is one and it hasn't been read lately. */
  async check(): Promise<void> {
    const page = leaguePageFromUrl(this.deps.href(), this.deps.today?.());
    if (page === null || this.busy) return;
    const fresh =
      this.last !== null &&
      this.last.key === keyOf(page) &&
      this.deps.now() - this.last.at < REFRESH_MS;
    if (fresh) return;
    this.busy = true;
    this.loggedEarly = false;
    try {
      this.outcome = await this.read(page);
    } finally {
      this.busy = false;
    }
    if (!this.loggedEarly) this.deps.log?.(this.outcome);
    this.emitNote(page);
    // The person signed in while the read was failing for lack of it: once more.
    const again = this.signedInMeanwhile && retryable(this.note);
    this.signedInMeanwhile = false;
    if (again) {
      this.last = null;
      await this.check();
    }
  }

  /** Tell the page how this read ended, once per read, if it still shows that league. */
  private emitNote(page: LeaguePage): void {
    if (this.noteSent) return;
    this.noteSent = true;
    const shown = leaguePageFromUrl(this.deps.href(), this.deps.today?.());
    if (shown === null || keyOf(shown) !== keyOf(page)) return;
    this.deps.onNote?.(this.note, page, this.drafted);
  }

  /** The person signed in to Handcuff (the worker says so). A read that failed for lack
   * of it, or because the server could not be reached, is made again: once for each
   * sign-in, and never when the league was read fine. */
  signedIn(): void {
    if (this.busy) {
      this.signedInMeanwhile = true;
      return;
    }
    if (!retryable(this.note)) return;
    this.last = null;
    void this.check();
  }

  /** Read the league now, whether or not it was read lately, and say how it ended.
   * Never throws. For the background reader, which keeps one reader per read. */
  async readNow(page: LeaguePage): Promise<ReadReport> {
    this.busy = true;
    this.loggedEarly = true;
    let text: string;
    try {
      text = await this.read(page);
    } catch {
      this.kind = "failed";
      text = "waivers: the read failed";
    } finally {
      this.busy = false;
    }
    return {
      kind: this.kind,
      text,
      historySent: this.historyOutcome === HISTORY_SENT,
      ...(this.finalDeferred ? { deferred: true as const } : {}),
      ...(this.empty ? { empty: true as const } : {}),
    };
  }

  private end(kind: ReadKind, text: string): string {
    this.kind = kind;
    return text;
  }

  /** Why ESPN gave no league: the person is signed out or it isn't theirs, it is gone,
   * or something else (a timeout, ESPN down). */
  private noLeague(): string {
    const status = this.failedStatus;
    if (status === 401 || status === 403) {
      this.note = "espn";
      return this.end("auth", "waivers: ESPN did not accept the login");
    }
    if (status === 404 || status === 410) return this.end("gone", "waivers: the league is gone");
    return this.end("failed", "waivers: couldn't read the league from ESPN");
  }

  /** The person's team (looked up by the page's SWID, or the remembered one), or the
   * text of why the read ends here. */
  private ownTeamOf(league: unknown): number | string {
    const known = this.deps.knownTeam;
    const team =
      known === undefined
        ? ownTeam(league, accountId(this.deps.cookies()))
        : hasTeam(league, known);
    if (team === null) {
      // Without an ESPN login the league may still be readable (a public one): say to log in,
      // not that the league isn't theirs.
      if (known === undefined) {
        this.note = accountId(this.deps.cookies()) === null ? "espn" : "not-yours";
      }
      return this.end(
        known === undefined ? "failed" : "team-gone",
        "waivers: none of this league's teams is yours",
      );
    }
    return team;
  }

  /** The league's last scoring period when the background reader finds it already past
   * (the season is over), else null. Only for a remembered team: a page a person opened
   * reads on as before. */
  private finalPeriodIfOver(league: unknown): number | null {
    if (this.deps.knownTeam === undefined) return null;
    const now = currentPeriod(league);
    const last = finalPeriod(league as Json);
    return now !== null && last !== null && now > last ? last : null;
  }

  /** The last read of a finished league: its history with every week up to and
   * including the last one (the final is only in ESPN once the period has moved on, so
   * this is the one read that can send it), then the Rivalries games. No waiver, lineup
   * or scouting read follows. */
  private async readFinal(
    page: LeaguePage,
    league: unknown,
    last: number,
    team: number,
  ): Promise<string> {
    // One history per wake (the background reader's limit): when this read was not
    // asked for a history, say so and let the worker choose the wake that reads it.
    if (this.deps.history !== true) {
      this.finalDeferred = true;
      this.kind = "season-over";
      return "waivers: this league's season is over; its final is read in a history round";
    }
    this.deps.log?.("history: this league's season is over, reading the final");
    const schedule = await this.json(scheduleUrl(page), {});
    this.historyOutcome = await this.readHistory(page, league, last + 1, schedule, team);
    // The games of the Rivalries tab, after the history (the server keeps them as long
    // as the history). If only this fails the league is still marked over.
    this.rivalriesOutcome = await this.readRivalries(page, league, team, schedule);
    this.kind = "season-over";
    return `waivers: this league's season is over; ${this.historyOutcome}`;
  }

  private async read(page: LeaguePage): Promise<string> {
    this.kind = "failed";
    this.finalDeferred = false;
    this.note = null;
    this.drafted = null;
    this.empty = false;
    this.noteSent = false;
    this.failedStatus = 0;
    this.historyOutcome = "";
    // Counted as read even if it fails, so a failing league is tried again only
    // after REFRESH_MS, not every minute.
    if (this.last?.key !== keyOf(page)) this.visiting = keyOf(page);
    this.last = { key: keyOf(page), at: this.deps.now() };
    const league = await this.json(leagueViewsUrl(page), {});
    if (league === null) return this.noLeague();
    const checked = this.ownTeamOf(league);
    if (typeof checked === "string") return checked;
    const team = checked;
    const over = this.finalPeriodIfOver(league);
    if (over !== null) return this.readFinal(page, league, over, team);
    // Before the waivers' own checks: a league can be practiced before its season.
    this.practiceOutcome = await this.sendPractice(page, league, team);
    this.deps.log?.(this.practiceOutcome);
    const period = (league as { scoringPeriodId?: unknown }).scoringPeriodId;
    if (!Number.isInteger(period)) {
      return this.noWeek(page, "waivers: no current week in the league");
    }
    const freeAgents = await this.readFreeAgents(page, period as number);
    // For the Lineup tab's opponent, the report card's games and the Rivalries tab;
    // a failed read only leaves those parts out.
    const schedule = await this.json(scheduleUrl(page), {});
    const made = waiverSnapshot(league, freeAgents ?? {}, team, page.season, schedule);
    if ("problem" in made) return this.noWeek(page, `waivers: ${made.problem}`);
    let result: string;
    try {
      result = await this.deps.send({
        kind: LEAGUE_MESSAGE,
        leagueId: page.leagueId,
        snapshot: made.snapshot,
        ...this.visitOf(page),
      });
    } catch {
      return "waivers: the extension's worker didn't answer";
    }
    if (arrived(result)) {
      this.kind = "sent";
      this.visiting = null;
    }
    this.drafted = draftedOf(league);
    this.empty = this.drafted === false || made.snapshot.teams.every((t) => t.players.length === 0);
    this.note = classifySend(result);
    // Say so now, before the slower reads (about a minute late in the season).
    this.emitNote(page);
    // Nobody signed in, or no server: the slower reads would only be refused too.
    if (this.deps.history === true && !retryable(this.note)) {
      await this.readSeason(page, { league, period: period as number, schedule, team, result });
    }
    return result;
  }

  /** The mark of a visit that the server hasn't had yet; the background reads never make one. */
  private visitOf(page: LeaguePage): { readonly visit?: true } {
    const first = this.visiting === keyOf(page) && this.deps.knownTeam === undefined;
    return first ? { visit: true } : {};
  }

  /** The slower reads after the waivers: history, rivalries and past drafts. */
  private async readSeason(
    page: LeaguePage,
    got: { league: unknown; period: number; schedule: unknown; team: number; result: string },
  ): Promise<void> {
    this.deps.log?.(got.result); // the waivers read is done: say so before the slower history
    this.loggedEarly = true;
    // ESPN's week counter stands at 19 all winter: never read past the league's last week.
    const last = finalPeriod(got.league as Json);
    const before = last === null ? got.period : Math.min(got.period, last + 1);
    this.historyOutcome = await this.readHistory(page, got.league, before, got.schedule, got.team);
    this.deps.log?.(this.historyOutcome);
    this.rivalriesOutcome = await this.readRivalries(page, got.league, got.team, got.schedule);
    this.deps.log?.(this.rivalriesOutcome);
    this.scoutingOutcome = await this.readPastDrafts(page);
    this.deps.log?.(this.scoutingOutcome);
  }

  /** A read with no weekly part, as before the season: past drafts are still read for
   * Scouting (issue #2436), once the server has just taken the league. */
  private async noWeek(page: LeaguePage, text: string): Promise<string> {
    if (this.deps.history !== true || this.practiceOutcome !== PRACTICE_SENT) return text;
    this.deps.log?.(text);
    this.loggedEarly = true;
    this.scoutingOutcome = await this.readPastDrafts(page);
    this.deps.log?.(this.scoutingOutcome);
    return text;
  }

  /** This period's free agents; the shorter list when ESPN doesn't give the long one. */
  private async readFreeAgents(page: LeaguePage, period: number): Promise<unknown> {
    const ask = async (limit?: number) => {
      const request = freeAgentsRequest(page, period, limit);
      return this.json(request.url, { "X-Fantasy-Filter": request.filter });
    };
    const answer = await ask();
    const listed = (answer as { players?: unknown } | null)?.players;
    return Array.isArray(listed) ? answer : ask(FREE_AGENTS_FALLBACK);
  }

  /** The season so far (rosters, points, moves) for the transaction report card:
   * read-only, one request per week for rosters and one for moves. ESPN is read
   * again at most every {@link HISTORY_REFRESH_MS} (and again soon after a failure);
   * in between the last history is sent again, as the server keeps cards for a week
   * at most (and not at all over a restart without a data key). */
  private async readHistory(
    page: LeaguePage,
    league: unknown,
    period: number,
    schedule: unknown,
    team: number,
  ): Promise<string> {
    const last = this.history;
    const fresh =
      last !== null && last.key === keyOf(page) && this.deps.now() - last.at < HISTORY_REFRESH_MS;
    if (fresh) return this.sendHistory(page.leagueId, last.snapshot);
    const readAt = this.deps.now();
    const known = new Map<number, { id: number; fullName: string; defaultPositionId: number }>();
    const weeks: { period: number; teams: ReturnType<typeof teamWeeks> }[] = [];
    const transactions: ReturnType<typeof parseTransactions> = [];
    if (period > 1) {
      this.deps.log?.(`history: reading ${period - 1} weeks from ESPN (about a minute)`);
    }
    for (let week = 1; week < period; week++) {
      const [roster, moves] = await Promise.all([
        this.json(rosterUrl(page, week), {}),
        this.json(transactionsUrl(page, week), {}),
      ]);
      if (roster === null || moves === null) return "history: couldn't read a week from ESPN";
      weeks.push({ period: week, teams: teamWeeks(roster, page.season, week, known) });
      transactions.push(...parseTransactions(moves));
    }
    // The feed lists every trade with its players; if it can't be read the trades are
    // worked out from the rosters instead.
    const feed = await this.json(activityUrl(page), { "X-Fantasy-Filter": ACTIVITY_FILTER });
    // The draft is a bonus: without it the report card still works.
    const drafted = draftOf(await this.json(draftUrl(page), {}), league);
    const made = historySnapshot(
      page.season,
      league,
      weeks,
      transactions,
      known,
      feed === null ? [] : parseActivity(feed),
      // The schedule is extra: a failed read only leaves the what-if standings out,
      // and makes the playoff odds draw the opponents of the weeks left at random.
      parseGames(schedule),
      drafted,
      parsePairings(schedule),
      parseBracket(schedule),
      team,
      await this.readRunning(page, league, period, known),
    );
    if ("problem" in made) return `history: ${made.problem}`;
    const snapshot = { ...made.snapshot, readAt };
    const result = await this.sendHistory(page.leagueId, snapshot);
    // Kept (and ESPN not asked again for a while) only once the server took it.
    if (result === HISTORY_SENT) {
      this.history = { key: keyOf(page), at: this.deps.now(), snapshot };
    }
    return result;
  }

  /** The transactions of the week under way, for "Lately" (one more request), and the
   * names of the players now on a roster. Nothing once the season is over, or when ESPN
   * doesn't answer: the history goes without them. */
  private async readRunning(
    page: LeaguePage,
    league: unknown,
    period: number,
    known: Parameters<typeof teamWeeks>[3],
  ): Promise<ReturnType<typeof parseTransactions>> {
    const last = finalPeriod(league as Json);
    if (last !== null && period > last) return [];
    const answer = await this.json(transactionsUrl(page, period), {});
    if (answer === null) return [];
    teamWeeks(league, page.season, period, known);
    return parseTransactions(answer);
  }

  /** The league's finished drafts for the scouting report: read from ESPN at most every
   * {@link HISTORY_REFRESH_MS} (they change once a season), sent again in between, as
   * the server may forget reports over a restart. */
  private async readPastDrafts(page: LeaguePage): Promise<string> {
    const last = this.scouted;
    const fresh =
      last !== null && last.key === keyOf(page) && this.deps.now() - last.at < HISTORY_REFRESH_MS;
    let snapshot: ScoutingSnapshot;
    if (fresh) {
      snapshot = last.snapshot;
    } else {
      const made = await readScouting(
        page,
        (url, headers) => this.json(url, headers),
        this.deps.digest ?? webDigest,
      );
      if ("problem" in made) return `scouting: ${made.problem}`;
      snapshot = made.snapshot;
    }
    let result: string;
    try {
      result = await this.deps.send({
        kind: LEAGUE_MESSAGE,
        leagueId: page.leagueId,
        snapshot,
        route: "scouting",
      });
    } catch {
      return "scouting: the extension's worker didn't answer";
    }
    if (result === SCOUTING_SENT && !fresh) {
      this.scouted = { key: keyOf(page), at: this.deps.now(), snapshot };
    }
    return result;
  }

  /** This season's and the earlier seasons' games for the Rivalries tab: one request
   * per season, at most every {@link HISTORY_REFRESH_MS}; in between the last games
   * are sent again (the server may forget them over a restart). */
  private async readRivalries(
    page: LeaguePage,
    league: unknown,
    team: number,
    standings: unknown,
  ): Promise<string> {
    const last = this.rivalries;
    if (
      last !== null &&
      last.key === keyOf(page) &&
      this.deps.now() - last.at < HISTORY_REFRESH_MS
    ) {
      return this.sendRivalries(page.leagueId, last.snapshot);
    }
    // This season: the teams and settings already read, with the schedule (the same
    // views as the real-league capture).
    if (standings === null) return "rivalries: couldn't read this season's games from ESPN";
    const current = {
      ...(league as object),
      schedule: (standings as { schedule?: unknown }).schedule,
    };
    const past = await Promise.all(
      rivalryPastSeasons(current, page.season).map(async (season) => ({
        season,
        payload: await this.json(seasonGamesUrl(page, season), {}),
      })),
    );
    const snapshot = rivalrySnapshot(page.season, current, past, team);
    if (snapshot === null) return "rivalries: no teams in this league";
    const result = await this.sendRivalries(page.leagueId, snapshot);
    if (result === RIVALRIES_SENT) {
      this.rivalries = { key: keyOf(page), at: this.deps.now(), snapshot };
    }
    return result;
  }

  private async sendRivalries(leagueId: string, snapshot: RivalrySnapshot): Promise<string> {
    try {
      return await this.deps.send({ kind: LEAGUE_MESSAGE, leagueId, snapshot, route: "rivalries" });
    } catch {
      return "rivalries: the extension's worker didn't answer";
    }
  }

  /** The league's settings and teams, for practicing a draft in it on the dashboard. */
  private async sendPractice(page: LeaguePage, league: unknown, team: number): Promise<string> {
    const snapshot: PracticeSnapshot = {
      season: page.season,
      teamId: team,
      league: leagueForServer(league),
    };
    try {
      return await this.deps.send({
        kind: LEAGUE_MESSAGE,
        leagueId: page.leagueId,
        snapshot,
        route: "practice",
      });
    } catch {
      return "practice: the extension's worker didn't answer";
    }
  }

  private async sendHistory(leagueId: string, snapshot: HistorySnapshot): Promise<string> {
    try {
      return await this.deps.send({
        kind: LEAGUE_MESSAGE,
        leagueId,
        snapshot,
        route: "transactions",
      });
    } catch {
      return "history: the extension's worker didn't answer";
    }
  }

  private async json(url: string, headers: Record<string, string>): Promise<unknown> {
    const controller = new AbortController();
    const timer = this.deps.setTimeout(() => controller.abort(), READ_TIMEOUT_MS);
    try {
      const reply = await this.deps.fetch(url, {
        credentials: "include",
        headers,
        signal: controller.signal,
      });
      if (!reply.ok) {
        this.failedStatus = reply.status;
        return null;
      }
      return await reply.json();
    } catch {
      this.failedStatus = 0;
      return null;
    } finally {
      this.deps.clearTimeout(timer);
    }
  }
}

/** A message that is a snapshot from our own reader, or null. */
export function snapshotMessage(message: unknown): SnapshotMessage | null {
  if (typeof message !== "object" || message === null) return null;
  const value = message as Record<string, unknown>;
  if (value.kind !== LEAGUE_MESSAGE) return null;
  if (typeof value.leagueId !== "string" || !/^\d{1,12}$/.test(value.leagueId)) return null;
  if (typeof value.snapshot !== "object" || value.snapshot === null) return null;
  const routes: readonly unknown[] = [
    undefined,
    "waivers",
    "transactions",
    "rivalries",
    "practice",
    "scouting",
  ];
  if (!routes.includes(value.route)) return null;
  if (value.visit !== undefined && value.visit !== true) return null;
  return value as unknown as SnapshotMessage;
}

export type PostFetch = (
  url: string,
  init: { method: "POST"; headers: Record<string, string>; body: string; signal: AbortSignal },
) => Promise<{
  status: number;
  json?(): Promise<unknown>;
  clone?(): { text(): Promise<string> };
}>;

/** Post a snapshot to the server (in the worker). Never throws; says what happened. */
/** Whether the waivers answer is about a newer season than the one sent. */
async function answersNewer(reply: { json?: () => Promise<unknown> }, sent: number) {
  const body = await reply.json?.().catch(() => null);
  const season = (body as { season?: unknown } | null | undefined)?.season;
  return typeof season === "number" && season > sent;
}

export async function sendSnapshot(
  server: { ok: true; url: string; token: string } | { ok: false; problem: string },
  message: SnapshotMessage,
  fetchFn: PostFetch,
  timeoutMs = READ_TIMEOUT_MS,
): Promise<string> {
  const route = message.route ?? "waivers";
  const label = route === "transactions" ? "history" : route;
  if (!server.ok) return `${label}: ${server.problem}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const reply = await fetchFn(`${server.url}/api/v1/espn/leagues/${message.leagueId}/${route}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(server.token === "" ? {} : { Authorization: `Bearer ${server.token}` }),
      },
      body: JSON.stringify(message.snapshot),
      signal: controller.signal,
    });
    if (reply.status !== 200) {
      if (
        typeof reply.json === "function" &&
        (await hostAnswered(reply as Parameters<typeof hostAnswered>[0]))
      )
        return `${label}: ${SERVER_OFF_RESULT}`;
      return `${label}: the server answered ${reply.status}`;
    }
    if (
      route === "waivers" &&
      (await answersNewer(reply, (message.snapshot as { season: number }).season))
    ) {
      return WAIVERS_LAST_SEASON;
    }
    return {
      waivers: WAIVERS_SENT,
      transactions: HISTORY_SENT,
      rivalries: RIVALRIES_SENT,
      practice: PRACTICE_SENT,
      scouting: SCOUTING_SENT,
    }[route];
  } catch {
    return `${label}: couldn't reach the server`;
  } finally {
    clearTimeout(timer);
  }
}
