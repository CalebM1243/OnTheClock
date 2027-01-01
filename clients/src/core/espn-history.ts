/**
 * A league's season so far, as the extension reads it from ESPN for the transaction
 * report card (`POST /api/v1/espn/leagues/{league}/transactions`, docs/TRANSACTIONS.md):
 * who was on each team each week and what they scored, and the completed trades,
 * waiver claims and free-agent adds. No account ids and no team or manager names:
 * teams are ESPN's team numbers, players their public ids and names.
 *
 * Shapes checked on a real league on 16 December 2026: `?view=mTransactions2
 * &scoringPeriodId=N` lists that period's transactions (the default view only lists
 * the last two); `WAIVER` and `FREEAGENT` with status `EXECUTED` carry `ADD`/`DROP`
 * items; a trade shows as `TRADE_ACCEPT` whose items are empty (its proposal is not
 * always listed), so completed trades are found from who moved between teams.
 * `?view=mRoster&scoringPeriodId=N` gives each team's roster and slot that period, with
 * the player's actual points in `stats` (season, period, source 0, split 1).
 */
import {
  finalPeriod,
  keeperCount,
  leagueName,
  READS,
  teamNames,
  type LeaguePage,
} from "./espn-waivers";
import { intOrNull, recordOf } from "./guards";

export { teamNames };

export const BENCH_SLOT = 20;
export const IR_SLOT = 21;
export const MAX_MOVES = 800;
export const MAX_WEEKS = 22;
const MAX_BRACKET_GAMES = 128; // the server's limit
const MAX_DIVISION_ID = 63; // the server's limit
const LAST_NFL_WEEK = 18;
const MAX_GAMES = 352; // 22 weeks of 16 games (the server's limit)

export interface HistoryTeamWeek {
  readonly id: number;
  readonly players: number[];
  readonly starters: number[];
  readonly points: Record<string, number>;
}
export interface HistoryMove {
  readonly kind: "trade" | "waiver" | "free_agent";
  readonly week: number;
  readonly sides: { team: number; gets: number[]; gives: number[] }[];
  /** When ESPN says it went through (ms); left out where it gives no time. */
  readonly at?: number;
}
export interface HistoryPick {
  readonly pick: number;
  readonly round: number;
  readonly team: number;
  readonly player: number;
  readonly amount?: number;
  readonly keeper?: boolean;
}
export const MAX_DRAFT_PICKS = 600;

export interface HistorySnapshot {
  readonly season: number;
  readonly lineupSlotCounts: Record<string, number>;
  readonly weeks: { week: number; teams: HistoryTeamWeek[] }[];
  readonly moves: HistoryMove[];
  /** When ESPN was read, in Unix milliseconds: a kept history is sent again for hours. */
  readonly readAt?: number;
  /** The moves of the week under way, for "Lately" alone: nothing is graded from them. */
  readonly running?: HistoryMove[];
  readonly players: { id: number; fullName: string; defaultPositionId: number }[];
  /** Team names as ESPN shows them (kept in the browser; the server keeps them a week at most, sealed if on disk). */
  readonly teams: { id: number; name: string; division?: number }[];
  /** ESPN's `draftSettings.keeperCount`: how many players a team keeps. */
  readonly keeperCount?: number;
  /** The league's own name and the person's own team (never a manager's name or account):
   * after the season this read is all the server keeps of the league. */
  readonly leagueName?: string;
  readonly teamId?: number;
  /** The league's finished draft, for the draft-vs-reality card (absent: none). */
  readonly draft?: HistoryPick[];
  readonly draftAuction?: boolean;
  /** Head-to-head games so far, for the what-if standings (absent: none read). */
  readonly games?: HistoryGame[];
  /** Who plays whom in regular-season weeks not finished yet, for the playoff odds. */
  readonly pairings?: HistoryPairing[];
  /** The winners bracket as ESPN plays it so far, for the title odds (absent: none read). */
  readonly bracket?: HistoryBracketGame[];
  /** Whether the league re-seeds after each playoff round. */
  readonly playoffReseed?: boolean;
  /** Scoring weeks in each playoff matchup period, first round first. */
  readonly playoffRoundWeeks?: number[];
  readonly regularWeeks?: number;
  /** Matchup number -> its NFL weeks, only when some matchup is longer than a week. */
  readonly matchupWeeks?: Record<string, number[]>;
  /** Each week the top half of the scoring gets one more win. */
  readonly medianGame?: true;
  readonly playoffTeams?: number;
  /** The league's last scoring week as ESPN names it (absent: not said). */
  readonly finalScoringPeriod?: number;
}
/** One game of the winners bracket (a consolation game is never one). A bye has no
 * `away`. `winner` is ESPN's own word for who won. */
export interface HistoryBracketGame {
  readonly week: number;
  readonly home: number;
  readonly away?: number;
  readonly winner: "HOME" | "AWAY" | "UNDECIDED";
}
export interface HistoryPairing {
  readonly week: number;
  readonly home: number;
  readonly away: number;
}
export interface HistoryGame extends HistoryPairing {
  readonly homeScore: number;
  readonly awayScore: number;
}

type Json = Record<string, unknown>;

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function rosterUrl(page: LeaguePage, period: number): string {
  return (
    `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` +
    `?view=mRoster&scoringPeriodId=${period}`
  );
}

export function transactionsUrl(page: LeaguePage, period: number): string {
  return (
    `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` +
    `?view=mTransactions2&scoringPeriodId=${period}`
  );
}

/** Where the league's draft is read from (picks, with prices for an auction). */
export function draftUrl(page: LeaguePage): string {
  return `${READS}/${page.season}/segments/0/leagues/${page.leagueId}?view=mDraftDetail`;
}

/** The finished draft's picks (team numbers and player ids only: no member ids), or
 * none while the draft is not complete. An auction is told by the league's draft type
 * (`settings.draftSettings.type` of the league read with `mSettings`) or by prices on
 * the picks. Shapes checked on a real snake league's capture (PR 332). */
export function draftOf(
  payload: unknown,
  league: unknown = {},
): { picks: HistoryPick[]; auction: boolean } {
  const detail = recordOf(recordOf(payload).draftDetail);
  const picks: HistoryPick[] = [];
  if (detail.drafted !== true) return { picks, auction: false };
  for (const raw of list(detail.picks)) {
    const pick = draftPick(recordOf(raw));
    if (pick !== null) picks.push(pick);
    if (picks.length >= MAX_DRAFT_PICKS) break;
  }
  const kind = recordOf(recordOf(recordOf(league).settings).draftSettings).type;
  return { picks, auction: kind === "AUCTION" || picks.some((p) => p.amount !== undefined) };
}

function draftPick(p: Json): HistoryPick | null {
  const pick = intOrNull(p.overallPickNumber);
  const round = intOrNull(p.roundId);
  const team = intOrNull(p.teamId);
  const player = intOrNull(p.playerId);
  if (pick === null || round === null || team === null || player === null) return null;
  if (pick < 1 || round < 1 || player === 0 || player === -1) return null;
  const bid = intOrNull(p.bidAmount);
  return {
    pick,
    round,
    team,
    player,
    ...(bid !== null && bid > 0 ? { amount: bid } : {}),
    ...(p.keeper === true ? { keeper: true } : {}),
  };
}

/** The whole season's schedule with each side's score so far (one request). */
export function scheduleUrl(page: LeaguePage): string {
  return `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` + "?view=mStandings";
}

/** The finished games in a schedule payload that have a score for both teams (a bye, an
 * unplayed week or a game ESPN still calls `UNDECIDED` is left out), at most
 * `MAX_WEEKS` weeks. */
export function parseGames(payload: unknown): HistoryGame[] {
  const out: HistoryGame[] = [];
  for (const raw of list(recordOf(payload).schedule)) {
    const game = recordOf(raw);
    const week = intOrNull(game.matchupPeriodId);
    const home = recordOf(game.home);
    const away = recordOf(game.away);
    const homeId = intOrNull(home.teamId);
    const awayId = intOrNull(away.teamId);
    const homeScore = home.totalPoints;
    const awayScore = away.totalPoints;
    if (
      game.winner === "UNDECIDED" ||
      week === null ||
      week < 1 ||
      week > MAX_WEEKS ||
      homeId === null ||
      awayId === null ||
      typeof homeScore !== "number" ||
      typeof awayScore !== "number" ||
      !Number.isFinite(homeScore) ||
      !Number.isFinite(awayScore) ||
      (homeScore === 0 && awayScore === 0)
    ) {
      continue;
    }
    out.push({
      week,
      home: homeId,
      away: awayId,
      homeScore: Math.round(homeScore * 100) / 100,
      awayScore: Math.round(awayScore * 100) / 100,
    });
  }
  return out;
}

/** Every listed pairing of two teams in a schedule payload, played or not, without
 * scores (a bye has one side only and is left out). */
export function parsePairings(payload: unknown): HistoryPairing[] {
  const out: HistoryPairing[] = [];
  for (const raw of list(recordOf(payload).schedule)) {
    const game = recordOf(raw);
    const week = intOrNull(game.matchupPeriodId);
    const home = intOrNull(recordOf(game.home).teamId);
    const away = intOrNull(recordOf(game.away).teamId);
    if (week === null || week < 1 || week > MAX_WEEKS || home === null || away === null) continue;
    out.push({ week, home, away });
  }
  return out;
}

/** The winners-bracket games of a schedule payload (`playoffTierType` is
 * `WINNERS_BRACKET`: consolation games are left out), with ESPN's `winner`. A game whose
 * home team ESPN has not named yet is left out; one without an away team is a bye. */
export function parseBracket(payload: unknown): HistoryBracketGame[] {
  const out: HistoryBracketGame[] = [];
  for (const raw of list(recordOf(payload).schedule)) {
    const game = recordOf(raw);
    if (game.playoffTierType !== "WINNERS_BRACKET") continue;
    const week = intOrNull(game.matchupPeriodId);
    const home = intOrNull(recordOf(game.home).teamId);
    const away = intOrNull(recordOf(game.away).teamId);
    if (week === null || week < 1 || week > MAX_WEEKS || home === null) continue;
    const winner = game.winner === "HOME" || game.winner === "AWAY" ? game.winner : "UNDECIDED";
    out.push({ week, home, ...(away === null ? {} : { away }), winner });
    if (out.length >= MAX_BRACKET_GAMES) break;
  }
  return out;
}

/** The league's Recent Activity feed (every trade with its exact players) as the ESPN
 * page asks for it: the page's own filter, up to 500 topics, trades are message type 244. */
export function activityUrl(page: LeaguePage): string {
  return (
    `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` +
    `/communication/?view=kona_league_communication`
  );
}
export const ACTIVITY_FILTER = JSON.stringify({
  topics: {
    filterType: { value: ["ACTIVITY_TRANSACTIONS"] },
    limit: 500,
    limitPerMessageSet: { value: 500 },
    offset: 0,
    sortMessageDate: { sortPriority: 1, sortAsc: false },
    sortFor: { sortPriority: 2, sortAsc: false },
    filterIncludeMessageTypeIds: { value: [244] },
  },
});

export interface ActivityTrade {
  readonly at: number;
  readonly items: { from: number; to: number; player: number }[];
}

/** Each completed trade in the activity feed: a topic of type 244 messages, one per
 * player moved (`from` and `to` are team numbers, `targetId` the player). */
export function parseActivity(payload: unknown): ActivityTrade[] {
  const out: ActivityTrade[] = [];
  for (const topicRaw of list(recordOf(payload).topics)) {
    const topic = recordOf(topicRaw);
    const at = intOrNull(topic.date);
    if (at === null || topic.isDeleted === true) continue;
    const items = list(topic.messages).flatMap((raw) => {
      const m = recordOf(raw);
      const from = intOrNull(m.from);
      const to = intOrNull(m.to);
      const player = intOrNull(m.targetId);
      return m.messageTypeId === 244 && from !== null && to !== null && player !== null
        ? [{ from, to, player }]
        : [];
    });
    if (items.length > 0) out.push({ at, items });
  }
  return out;
}

/** A time the server takes, as the `at` of a move; nothing for one that isn't. */
function atPart(time: number | null): { at?: number } {
  return time !== null && time >= 0 && time <= 1e13 ? { at: time } : {};
}

/** A trade from the feed: two teams, each getting something, or null. */
function activityMove(trade: ActivityTrade, week: number): HistoryMove | null {
  const teams = [...new Set(trade.items.flatMap((i) => [i.from, i.to]))].sort((a, b) => a - b);
  if (teams.length !== 2) return null;
  const sides = teams.map((team) => ({
    team,
    gets: trade.items.filter((i) => i.to === team).map((i) => i.player),
    gives: trade.items.filter((i) => i.from === team).map((i) => i.player),
  }));
  if (sides.some((side) => side.gets.length === 0 || side.gives.length === 0)) return null;
  return { kind: "trade", week, sides, ...atPart(trade.at) };
}

/** Whether a trade has the same players as one from the feed. */
function inFeed(move: HistoryMove, feed: readonly HistoryMove[]): boolean {
  const key = (m: HistoryMove): string =>
    m.sides
      .flatMap((side) => side.gets)
      .sort((a, b) => a - b)
      .join(",");
  return feed.some((f) => key(f) === key(move));
}

function feedTrades(
  transactions: readonly Transaction[],
  activity: readonly ActivityTrade[],
): HistoryMove[] {
  return activity.flatMap((trade) => {
    const week = weekOfTrade(trade, transactions);
    const move = week === null ? null : activityMove(trade, week);
    return move === null ? [] : [move];
  });
}

/** The week a feed trade happened in: that of the executed accept closest in time. */
/** A trade's accept is processed within hours of its feed topic; a farther one is another
 * trade's (a trade of the current week, not yet read, has none). */
export const MAX_ACCEPT_GAP_MS = 24 * 3600 * 1000;

function weekOfTrade(trade: ActivityTrade, transactions: readonly Transaction[]): number | null {
  let best: { gap: number; week: number } | null = null;
  for (const t of transactions) {
    // A real league also lists accepts with no status for trades its feed shows as done.
    const counts = t.status === "EXECUTED" || t.status === null;
    if (t.type !== "TRADE_ACCEPT" || !counts || t.processed === null) continue;
    const gap = Math.abs(t.processed - trade.at);
    if (gap > MAX_ACCEPT_GAP_MS) continue;
    if (best === null || gap < best.gap) best = { gap, week: t.period };
  }
  return best === null ? null : best.week;
}

type Known = Map<number, { id: number; fullName: string; defaultPositionId: number }>;

/** The player's real points in one period: season, period, source 0 (actual), split 1. */
function periodPoints(player: Json, season: number, period: number): number | null {
  for (const statRaw of list(player.stats)) {
    const stat = recordOf(statRaw);
    if (
      stat.seasonId === season &&
      stat.scoringPeriodId === period &&
      stat.statSourceId === 0 &&
      stat.statSplitTypeId === 1 &&
      typeof stat.appliedTotal === "number" &&
      Number.isFinite(stat.appliedTotal)
    ) {
      return Math.round(stat.appliedTotal * 100) / 100;
    }
  }
  return null;
}

function noteName(playerId: number, player: Json, known: Known): void {
  const position = intOrNull(player.defaultPositionId);
  if (position === null || known.has(playerId)) return;
  const name = typeof player.fullName === "string" ? player.fullName : "";
  known.set(playerId, { id: playerId, fullName: name.slice(0, 80), defaultPositionId: position });
}

/** One period's teams: roster, starters and each player's points that period. */
export function teamWeeks(
  payload: unknown,
  season: number,
  period: number,
  known: Known,
): HistoryTeamWeek[] {
  const out: HistoryTeamWeek[] = [];
  for (const raw of list(recordOf(payload).teams)) {
    const team = recordOf(raw);
    const id = intOrNull(team.id);
    if (id === null) continue;
    const players: number[] = [];
    const starters: number[] = [];
    const points: Record<string, number> = {};
    for (const entryRaw of list(recordOf(team.roster).entries)) {
      const entry = recordOf(entryRaw);
      const playerId = intOrNull(entry.playerId);
      if (playerId === null) continue;
      players.push(playerId);
      const slot = intOrNull(entry.lineupSlotId);
      if (slot !== null && slot !== BENCH_SLOT && slot !== IR_SLOT) starters.push(playerId);
      const player = recordOf(recordOf(entry.playerPoolEntry).player);
      noteName(playerId, player, known);
      const scored = periodPoints(player, season, period);
      if (scored !== null) points[String(playerId)] = scored;
    }
    out.push({ id, players, starters, points });
  }
  return out;
}

interface Transaction {
  readonly id: string;
  readonly type: string;
  /** null: ESPN gave no status (a real league lists some trade accepts this way). */
  readonly status: string | null;
  readonly period: number;
  readonly team: number | null;
  readonly processed: number | null;
  /** An accepted trade's proposal (which lists the exact players), when ESPN gives one. */
  readonly related: string | null;
  readonly items: { type: string; from: number; to: number; player: number }[];
}

export function parseTransactions(payload: unknown): Transaction[] {
  const out: Transaction[] = [];
  for (const raw of list(recordOf(payload).transactions)) {
    const t = recordOf(raw);
    if (typeof t.id !== "string") continue;
    const items = list(t.items).flatMap((itemRaw) => {
      const item = recordOf(itemRaw);
      const player = intOrNull(item.playerId);
      const from = intOrNull(item.fromTeamId);
      const to = intOrNull(item.toTeamId);
      return typeof item.type === "string" && player !== null && from !== null && to !== null
        ? [{ type: item.type, from, to, player }]
        : [];
    });
    out.push({
      id: t.id,
      type: String(t.type),
      status: typeof t.status === "string" ? t.status : null,
      period: intOrNull(t.scoringPeriodId) ?? 0,
      team: intOrNull(t.teamId),
      // Most accepts on a real league carry only `proposedDate` (the moment it was
      // accepted, within a second of its feed topic); `processDate` is often missing.
      processed: intOrNull(t.processDate) ?? intOrNull(t.proposedDate),
      related: typeof t.relatedTransactionId === "string" ? t.relatedTransactionId : null,
      items,
    });
  }
  return out;
}

/** A completed waiver claim or free-agent add, or null for anything else. */
function pickupOf(t: Transaction): HistoryMove | null {
  const pickup = t.type === "WAIVER" || t.type === "FREEAGENT";
  if (!pickup || t.status !== "EXECUTED" || t.team === null) return null;
  const gets = t.items.filter((i) => i.type === "ADD").map((i) => i.player);
  const gives = t.items.filter((i) => i.type === "DROP").map((i) => i.player);
  if (gets.length + gives.length === 0) return null;
  return {
    kind: t.type === "WAIVER" ? "waiver" : "free_agent",
    week: t.period,
    sides: [{ team: t.team, gets, gives }],
    ...atPart(t.processed),
  };
}

/** A completed trade as its proposal listed it, or null (no proposal kept, or not two teams). */
function exactTrade(accept: Transaction, proposal: Transaction | undefined): HistoryMove | null {
  const items = proposal?.items.filter((i) => i.type === "TRADE") ?? [];
  const teams = [...new Set(items.flatMap((i) => [i.from, i.to]))].sort((a, b) => a - b);
  if (items.length === 0 || teams.length !== 2) return null;
  return {
    kind: "trade",
    week: accept.period,
    ...atPart(accept.processed),
    sides: teams.map((team) => ({
      team,
      gets: items.filter((i) => i.to === team).map((i) => i.player),
      gives: items.filter((i) => i.from === team).map((i) => i.player),
    })),
  };
}

/** Completed waiver claims and free-agent adds, and completed trades: as the
 * accepted proposal lists them where ESPN kept it, else (found from who moved between
 * teams in a period that has an accepted trade) from the roster changes. */
export function movesOf(
  transactions: readonly Transaction[],
  weeks: readonly { week: number; teams: HistoryTeamWeek[] }[],
  activity: readonly ActivityTrade[] = [],
): HistoryMove[] {
  const fromFeed = feedTrades(transactions, activity);
  const seen = new Set<string>();
  const moves: HistoryMove[] = [];
  const bought = new Map<number, Set<number>>();
  const tradePeriods = new Set<number>();
  const proposals = new Map<string, Transaction>();
  for (const t of transactions) if (t.type === "TRADE_PROPOSAL") proposals.set(t.id, t);
  const settled = new Set<string>();
  const note = (period: number, move: HistoryMove): void => {
    const set = bought.get(period) ?? new Set<number>();
    move.sides.forEach((side) => side.gets.forEach((p) => set.add(p)));
    bought.set(period, set);
  };
  for (const t of transactions) {
    if (seen.has(t.id)) continue;
    seen.add(t.id);
    const move =
      t.type === "TRADE_ACCEPT" ? acceptedTrade(t, proposals, settled, fromFeed) : pickupOf(t);
    if (move === "inferred" && fromFeed.length === 0) tradePeriods.add(t.period);
    if (move === null || move === "inferred" || move === "settled") continue;
    note(t.period, move);
    moves.push(move);
  }
  moves.push(...fromFeed);
  moves.push(...inferredTrades(weeks, tradePeriods, bought));
  return moves.slice(0, MAX_MOVES);
}

function gamesPart(games: readonly HistoryGame[]): { games?: HistoryGame[] } {
  return games.length > 0 ? { games: games.slice(0, MAX_GAMES) } : {};
}

/** The completed moves of the week under way: pickups, and trades not among `finished`.
 * A trade with no proposal kept waits for the week to end, where the rosters tell it. */
function runningPart(
  transactions: readonly Transaction[],
  activity: readonly ActivityTrade[],
  finished: readonly HistoryMove[],
): { running?: HistoryMove[] } {
  const running = movesOf(transactions, [], activity).filter(
    (move) => move.kind !== "trade" || !inFeed(move, finished),
  );
  return running.length > 0 ? { running } : {};
}

function inferredTrades(
  weeks: readonly { week: number; teams: HistoryTeamWeek[] }[],
  tradePeriods: ReadonlySet<number>,
  bought: ReadonlyMap<number, ReadonlySet<number>>,
): HistoryMove[] {
  const moves: HistoryMove[] = [];
  for (let i = 1; i < weeks.length; i++) {
    const now = weeks[i] as (typeof weeks)[number];
    const before = weeks[i - 1] as (typeof weeks)[number];
    if (!tradePeriods.has(now.week) && !tradePeriods.has(before.week)) continue;
    moves.push(...tradesBetween(before, now, bought.get(now.week) ?? new Set()));
  }
  return moves;
}

/** An accepted trade: its exact move, "settled" (already given by another team's accept
 * of the same proposal), "inferred" (no proposal kept: find it from the rosters) or null
 * (not an executed accept). */
function acceptedTrade(
  accept: Transaction,
  proposals: ReadonlyMap<string, Transaction>,
  settled: Set<string>,
  fromFeed: readonly HistoryMove[],
): HistoryMove | "settled" | "inferred" | null {
  if (accept.status !== "EXECUTED") return null;
  const id = accept.related;
  if (id !== null && settled.has(id)) return "settled";
  const exact = id === null ? null : exactTrade(accept, proposals.get(id));
  if (exact === null || id === null) return "inferred";
  settled.add(id);
  return inFeed(exact, fromFeed) ? "settled" : exact; // the feed has it already
}

function tradesBetween(
  before: { week: number; teams: HistoryTeamWeek[] },
  now: { week: number; teams: HistoryTeamWeek[] },
  pickedUp: ReadonlySet<number>,
): HistoryMove[] {
  const had = new Map<number, Set<number>>();
  for (const team of before.teams) had.set(team.id, new Set(team.players));
  const sent = new Map<string, number[]>(); // "from>to" -> players
  for (const team of now.teams) {
    for (const player of team.players) {
      if (pickedUp.has(player) || had.get(team.id)?.has(player)) continue;
      for (const [other, players] of had) {
        if (other !== team.id && players.has(player)) {
          const key = `${other}>${team.id}`;
          sent.set(key, [...(sent.get(key) ?? []), player]);
        }
      }
    }
  }
  const moves: HistoryMove[] = [];
  const done = new Set<string>();
  for (const [key, players] of sent) {
    const [from, to] = key.split(">").map(Number) as [number, number];
    const pair = [from, to].sort((a, b) => a - b).join("-");
    if (done.has(pair)) continue;
    done.add(pair);
    const back = sent.get(`${to}>${from}`) ?? [];
    // One team getting nothing is a piece of a bigger swap that can't be told apart here.
    if (back.length === 0) continue;
    moves.push({
      kind: "trade",
      week: now.week,
      sides: [
        { team: to, gets: players, gives: back },
        { team: from, gets: back, gives: players },
      ],
    });
  }
  return moves;
}

/** How many weeks count toward the standings and how many teams make the playoffs. */
function seasonSplit(league: unknown): {
  regularWeeks?: number;
  playoffTeams?: number;
  playoffReseed?: boolean;
  playoffRoundWeeks?: number[];
  matchupWeeks?: Record<string, number[]>;
} {
  const schedule = recordOf(recordOf(recordOf(league).settings).scheduleSettings);
  const regular = intOrNull(schedule.matchupPeriodCount);
  const playoffs = intOrNull(schedule.playoffTeamCount);
  // Scoring weeks of each playoff matchup period (`matchupPeriods`: period -> weeks).
  const periods = recordOf(schedule.matchupPeriods);
  const lengths = Object.keys(periods)
    .map(Number)
    .filter((n) => Number.isInteger(n) && regular !== null && n > regular)
    .sort((a, b) => a - b)
    .map((n) => list(periods[String(n)]).length);
  const matchups = matchupWeeks(periods);
  const sane = lengths.length > 0 && lengths.length <= 8 && lengths.every((n) => n >= 1 && n <= 4);
  return {
    ...(typeof schedule.playoffReseed === "boolean"
      ? { playoffReseed: schedule.playoffReseed }
      : {}),
    ...(sane ? { playoffRoundWeeks: lengths } : {}),
    ...(matchups === null ? {} : { matchupWeeks: matchups }),
    ...(regular !== null && regular >= 1 && regular <= MAX_WEEKS ? { regularWeeks: regular } : {}),
    ...(playoffs !== null && playoffs >= 1 && playoffs <= 32 ? { playoffTeams: playoffs } : {}),
  };
}

/** ESPN's `matchupPeriods` (matchup number -> scoring weeks) as the server takes it, or
 * null when every matchup is one week or the calendar makes no sense. */
function matchupWeeks(periods: Json): Record<string, number[]> | null {
  const out: Record<string, number[]> = {};
  const seen = new Set<number>();
  let long = false;
  for (const [key, value] of Object.entries(periods)) {
    const matchup = Number(key);
    const weeks = list(value).map(intOrNull);
    if (!Number.isInteger(matchup) || matchup < 1 || matchup > MAX_WEEKS) return null;
    if (weeks.length < 1 || weeks.length > 4) return null;
    for (const week of weeks) {
      if (week === null || week < 1 || week > LAST_NFL_WEEK || seen.has(week)) return null;
      seen.add(week);
    }
    long ||= weeks.length > 1;
    out[key] = weeks as number[];
  }
  return long ? out : null;
}

/** The schedule's parts the playoff odds use: unfinished regular-season pairings, the bracket. */
function schedulePart(
  pairings: readonly HistoryPairing[],
  bracket: readonly HistoryBracketGame[],
  finished: number,
  regularWeeks: number | undefined,
  matchupWeeks: Record<string, number[]> | undefined,
): { pairings?: HistoryPairing[]; bracket?: HistoryBracketGame[] } {
  // A pairing counts matchups and `finished` NFL weeks: compare the matchup's last week.
  const lastWeek = (matchup: number): number => Math.max(...(matchupWeeks?.[matchup] ?? [matchup]));
  const ahead = pairings.filter(
    (p) => lastWeek(p.week) > finished && p.week <= (regularWeeks ?? MAX_WEEKS),
  );
  return {
    ...(ahead.length > 0 ? { pairings: ahead.slice(0, MAX_GAMES) } : {}),
    ...(bracket.length > 0 ? { bracket: bracket.slice(0, MAX_BRACKET_GAMES) } : {}),
  };
}

function lastWeekPart(league: Record<string, unknown>): { finalScoringPeriod?: number } {
  const last = finalPeriod(league);
  return last === null ? {} : { finalScoringPeriod: last };
}

/** The league's name, and whose team is the person's. */
function ownPart(league: unknown, teamId?: number): { leagueName?: string; teamId?: number } {
  const { name } = leagueName(recordOf(recordOf(league).settings));
  return {
    ...(name === undefined ? {} : { leagueName: name }),
    ...(teamId === undefined ? {} : { teamId }),
  };
}

/** Whether the league gives the week's top half an extra win. */
function bonusWins(league: unknown): { medianGame?: true } {
  const scoring = recordOf(recordOf(recordOf(league).settings).scoringSettings);
  return scoring.scoringEnhancementType === "WIN_BONUS_TOP_HALF" ? { medianGame: true } : {};
}

/** The teams' names, each with its division when ESPN gives it one. */
function teamsWithDivisions(league: unknown): { id: number; name: string; division?: number }[] {
  const divisions = new Map<number, number>();
  for (const raw of list(recordOf(league).teams)) {
    const id = intOrNull(recordOf(raw).id);
    const division = intOrNull(recordOf(raw).divisionId);
    if (id !== null && division !== null && division >= 0 && division <= MAX_DIVISION_ID) {
      divisions.set(id, division);
    }
  }
  return teamNames(league).map((team) => {
    const division = divisions.get(team.id);
    return division === undefined ? team : { ...team, division };
  });
}

export function historySnapshot(
  season: number,
  league: unknown,
  weekPayloads: readonly { period: number; teams: HistoryTeamWeek[] }[],
  transactions: readonly Transaction[],
  players: Known,
  activity: readonly ActivityTrade[] = [],
  games: readonly HistoryGame[] = [],
  draft?: { picks: HistoryPick[]; auction: boolean },
  pairings: readonly HistoryPairing[] = [],
  bracket: readonly HistoryBracketGame[] = [],
  ownTeamId?: number,
  underWay: readonly Transaction[] = [],
): { snapshot: HistorySnapshot } | { problem: string } {
  const slots = recordOf(recordOf(recordOf(league).settings).rosterSettings).lineupSlotCounts;
  const lineupSlotCounts: Record<string, number> = {};
  for (const [key, count] of Object.entries(recordOf(slots))) {
    if (/^\d+$/.test(key) && typeof count === "number" && count >= 0 && count <= 20) {
      lineupSlotCounts[key] = count;
    }
  }
  const weeks = weekPayloads
    .filter((w) => w.teams.some((t) => t.starters.length > 0))
    .slice(0, MAX_WEEKS)
    .map((w) => ({ week: w.period, teams: w.teams }));
  if (weeks.length === 0) return { problem: "no week has been played yet" };
  if (Object.keys(lineupSlotCounts).length === 0) return { problem: "the league has no lineup" };
  const moves = movesOf(transactions, weeks, activity);
  const split = seasonSplit(league);
  const finished = Math.max(...weeks.map((w) => w.week));
  return {
    snapshot: {
      season,
      lineupSlotCounts,
      weeks,
      moves,
      players: [...players.values()],
      ...gamesPart(games),
      ...schedulePart(pairings, bracket, finished, split.regularWeeks, split.matchupWeeks),
      ...split,
      ...bonusWins(league),
      ...lastWeekPart(recordOf(league)),
      ...keeperCount(recordOf(recordOf(league).settings)),
      teams: teamsWithDivisions(league),
      ...ownPart(league, ownTeamId),
      ...runningPart(underWay, activity, moves),
      ...(draft !== undefined && draft.picks.length > 0
        ? { draft: draft.picks, draftAuction: draft.auction }
        : {}),
    },
  };
}
