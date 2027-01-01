/**
 * An ESPN league page, as the extension reads it for the waiver helper: which pages
 * count, where the league and its free agents are read from, and the snapshot the
 * server gets (`POST /api/v1/espn/leagues/{league}/waivers`, docs/WAIVERS.md).
 *
 * The snapshot carries each team's starters and the person's opponent this matchup
 * (the Lineup tab, docs/LINEUP.md).
 *
 * The snapshot carries no account ids and no manager names: teams are ESPN's team
 * numbers with the team names ESPN shows and their records (for the trade analyzer),
 * players their public ids, names, positions, NFL teams, injury status and ESPN's
 * projections. Which team is the person's own is worked out in the
 * page (the account id never leaves it). Shapes were checked on two real leagues on
 * 15 December 2026.
 *
 * Nothing here talks to anything; `espn-league.ts` does, and the tests check these
 * on their own.
 */
import { espnPicture } from "./team-pictures";
import { isRecord } from "./guards";

export interface LeaguePage {
  readonly leagueId: string;
  readonly season: number;
}

/** An ESPN football league page that is not a draft room
 * (`fantasy.espn.com/football/<page>?leagueId=..[&seasonId=..]`), or null. */
export function leaguePageFromUrl(href: string, today: Date = new Date()): LeaguePage | null {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (url.hostname !== "fantasy.espn.com" || !url.pathname.startsWith("/football/")) return null;
  if (/^\/football\/draft/i.test(url.pathname)) return null;
  const leagueId = url.searchParams.get("leagueId");
  if (leagueId === null || !/^\d{1,12}$/.test(leagueId)) return null;
  const seasonText = url.searchParams.get("seasonId");
  // In-season pages are for the season that started last autumn; in January and
  // February that is last year's.
  const guess = today.getUTCMonth() < 2 ? today.getUTCFullYear() - 1 : today.getUTCFullYear();
  const season = seasonText !== null && /^\d{4}$/.test(seasonText) ? Number(seasonText) : guess;
  return { leagueId, season };
}

export const READS = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons";

export function leagueViewsUrl(page: LeaguePage): string {
  return (
    `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` +
    "?view=mSettings&view=mRoster&view=mTeam&view=mStatus"
  );
}

/** Free agents asked for. On 2025 Sleeper leagues replayed as a stand-in, the helper's
 * best pickup was outside the 100 most-owned 11.5% of the time, outside 250 2.1%. */
export const FREE_AGENTS = 250;
/** Asked for when ESPN doesn't answer {@link FREE_AGENTS}. */
export const FREE_AGENTS_FALLBACK = 100;
/** The most players the server takes in a snapshot (`MAX_PLAYERS`). */
export const MAX_SNAPSHOT_PLAYERS = 2000;

/** This period's best free agents and players on waivers, by how widely they are
 * owned, with ESPN's season projection (`10<season>`) and this period's
 * (`11<season><period>`) in the league's scoring. */
export function freeAgentsRequest(
  page: LeaguePage,
  period: number,
  limit: number = FREE_AGENTS,
): { url: string; filter: string } {
  return {
    url:
      `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` +
      `?view=kona_player_info&scoringPeriodId=${period}`,
    filter: JSON.stringify({
      players: {
        filterStatus: { value: ["FREEAGENT", "WAIVERS"] },
        limit,
        sortPercOwned: { sortPriority: 1, sortAsc: false },
        filterStatsForTopScoringPeriodIds: {
          value: 2,
          additionalValue: [`10${page.season}`, `11${page.season}${period}`],
        },
      },
    }),
  };
}

type Json = Record<string, unknown>;

function int(value: unknown): number | null {
  return Number.isInteger(value) ? (value as number) : null;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

/** The league's current scoring period, or null. */
export function currentPeriod(league: unknown): number | null {
  if (!isRecord(league)) return null;
  const period = int(league.scoringPeriodId);
  return period !== null && period >= 1 && period <= 25 ? period : null;
}

/** The team whose owners include `accountId` (ESPN's `{GUID}` from the page's own
 * SWID cookie; compared here, never sent), or null. */
export function ownTeam(league: unknown, accountId: string | null): number | null {
  if (accountId === null || !isRecord(league)) return null;
  const wanted = accountId.trim().toUpperCase();
  if (!/^\{[0-9A-F-]{36}\}$/.test(wanted)) return null;
  for (const team of list(league.teams).slice(0, 64)) {
    if (!isRecord(team)) continue;
    const owners = list(team.owners).filter((o): o is string => typeof o === "string");
    if (owners.some((o) => o.trim().toUpperCase() === wanted)) return int(team.id);
  }
  return null;
}

export interface SnapshotPlayer {
  readonly id: number;
  readonly fullName: string;
  readonly defaultPositionId: number;
  readonly proTeamId: number | null;
  readonly injuryStatus: string | null;
  readonly projected: number | null;
  readonly seasonProjected: number | null;
  /** ESPN's average per game for `seasonProjected` (its games still to play). */
  readonly seasonPerGame: number | null;
  /** What he has scored this scoring period; left out when nothing yet. */
  readonly actual?: number;
  /** For a free player, ESPN's `FREEAGENT` or `WAIVERS`, and when his waivers run
   * (epoch ms): whether he can be added now or only claimed. */
  readonly status?: string;
  readonly waiverProcessDate?: number;
  /** ESPN's `rosterLocked`, on the person's own players: their game has started, so
   * they can't be dropped. Left out when false. */
  readonly rosterLocked?: boolean;
}

export interface WaiverSnapshot {
  readonly season: number;
  /** The league's own name (ESPN's `settings.name`), trimmed and cut at 100 characters;
   * absent when ESPN sends none. Shown as text only; never logged. */
  readonly name?: string;
  /** ESPN's `draftSettings.keeperCount`: how many players a team keeps. */
  readonly keeperCount?: number;
  readonly period: number;
  readonly teamId: number;
  readonly lineupSlotCounts: Record<string, number>;
  readonly faabBudget: number | null;
  readonly positionLimits?: Readonly<Record<string, number>>;
  readonly minimumBid?: number;
  readonly faabSpent: number;
  readonly teams: SnapshotTeam[];
  readonly players: SnapshotPlayer[];
  /** Regular-season matchup periods and playoff teams (the trade analyzer's odds). */
  readonly regularWeeks: number | null;
  readonly playoffTeams: number | null;
  /** Whom the person's team plays this matchup, and how many NFL weeks it lasts (the
   * Lineup tab's win odds); absent when the schedule couldn't be read. */
  readonly opponentTeamId?: number;
  readonly matchupWeeks?: number;
  /** Every game of this matchup by team number, for the league's other scores. */
  readonly games?: [number, number][];
  /** The last scoring period, playoffs included: no week after it is valued. */
  readonly finalScoringPeriod: number | null;
  /** The league's first scoring period (a Knockout league may start mid-season). */
  readonly firstScoringPeriod: number | null;
  /** ESPN's `scoringType`; with {@link WaiverSnapshot.leagueType}, what marks a
   * Knockout (guillotine) league. */
  readonly scoringType: string | null;
  /** The league's scoring rules (ESPN's `scoringSettings.scoringItems`), kept with the
   * server's weekly copy of ESPN's numbers so they can be measured later. */
  readonly scoringItems: ScoringItem[];
  /** ESPN's `status.createdAsLeagueType` (6: Knockout). */
  readonly leagueType: number | null;
  /** ESPN's `draftDetail.drafted`; null when ESPN doesn't say. A league that hasn't
   * drafted is kept for weeks on the server, not a week (issue #997). */
  readonly drafted: boolean | null;
  /** When the league's trades close (epoch ms), or null: no deadline. */
  readonly tradeDeadline: number | null;
  /** The person's own starting lineup: who has played keeps his slot. */
  readonly lineup: SnapshotSeat[];
  /** The players' `actual` scores were read (the Lineup tab's live odds). */
  readonly actuals: true;
}

/** One of the person's own starters as ESPN has the lineup now. */
export interface SnapshotSeat {
  readonly playerId: number;
  readonly slotId: number;
  readonly locked: boolean;
}

export interface ScoringItem {
  readonly statId: number;
  readonly points: number;
  /** Points by lineup slot id where they differ. */
  readonly pointsOverrides?: Record<string, number>;
}

export interface SnapshotTeam {
  readonly id: number;
  readonly players: number[];
  readonly reserve: number[];
  /** Players set in a starting slot. */
  readonly starters: number[];
  /** ESPN's team name (never a manager's), and the record so far: the trade
   * analyzer's labels and playoff odds. */
  readonly name?: string;
  /** The team's picture, only when ESPN's own picture servers hold it. */
  readonly logo?: string;
  readonly wins?: number;
  readonly losses?: number;
  readonly ties?: number;
  readonly pointsFor?: number;
  /** FAAB used, as ESPN counts it: bids, plus budget traded away, less budget
   * received, so it can be below zero. */
  readonly faabSpent?: number;
  /** Place in the waiver order (1 = first). */
  readonly waiverRank?: number;
  /** Knockout leagues: the week the team went out, 0 while it is still in. Left out
   * when ESPN doesn't say. */
  readonly eliminatedInWeek?: number;
}

const BENCH_SLOT = 20;
const IR_SLOT = 21;

/** The team's starters (not bench or IR), with ESPN's `lineupLocked`. */
export function startingLineup(league: Json, teamId: number): SnapshotSeat[] {
  const team = list(league.teams).find((t) => isRecord(t) && int(t.id) === teamId);
  const roster = isRecord(team) && isRecord(team.roster) ? team.roster : {};
  const out: SnapshotSeat[] = [];
  for (const entry of list(roster.entries).slice(0, 60)) {
    if (!isRecord(entry) || !isRecord(entry.playerPoolEntry)) continue;
    const player = entry.playerPoolEntry.player;
    const playerId = isRecord(player) ? int(player.id) : null;
    const slotId = int(entry.lineupSlotId);
    if (playerId === null || slotId === null) continue;
    if (slotId === BENCH_SLOT || slotId === IR_SLOT) continue;
    const locked = entry.playerPoolEntry.lineupLocked === true || entry.lineupLocked === true;
    out.push({ playerId, slotId, locked });
  }
  return out;
}

/** What the player has scored in this scoring period (ESPN's actual, not projected,
 * stats), or null when there is nothing yet. */
function scored(player: Json, season: number, period: number): number | null {
  for (const stat of list(player.stats).slice(0, 40)) {
    if (!isRecord(stat)) continue;
    if (stat.seasonId !== season || stat.statSourceId !== 0) continue;
    if (stat.scoringPeriodId !== period || stat.statSplitTypeId !== 1) continue;
    const value = stat.appliedTotal;
    return typeof value === "number" && Number.isFinite(value)
      ? Math.max(-100, Math.min(1000, Math.round(value * 100) / 100))
      : null;
  }
  return null;
}

/** ESPN's projection in the league's scoring for one period (0: the season): its
 * total, or its average per game. */
function projection(
  player: Json,
  season: number,
  period: number,
  field: "appliedTotal" | "appliedAverage" = "appliedTotal",
): number | null {
  for (const stat of list(player.stats).slice(0, 40)) {
    if (!isRecord(stat)) continue;
    if (stat.seasonId !== season || stat.statSourceId !== 1) continue;
    if (stat.scoringPeriodId !== period || stat.statSplitTypeId !== (period === 0 ? 0 : 1)) {
      continue;
    }
    const value = stat[field];
    return typeof value === "number" && Number.isFinite(value)
      ? Math.round(value * 100) / 100
      : null;
  }
  return null;
}

function playerFrom(raw: unknown, season: number, period: number): SnapshotPlayer | null {
  if (!isRecord(raw)) return null;
  const id = int(raw.id);
  const position = int(raw.defaultPositionId);
  if (id === null || position === null) return null;
  const name = typeof raw.fullName === "string" ? raw.fullName.slice(0, 80) : String(id);
  const injury = typeof raw.injuryStatus === "string" ? raw.injuryStatus.slice(0, 40) : null;
  const actual = scored(raw, season, period);
  return {
    id,
    fullName: name,
    defaultPositionId: position,
    proTeamId: int(raw.proTeamId),
    injuryStatus: injury,
    projected: projection(raw, season, period),
    seasonProjected: projection(raw, season, 0),
    seasonPerGame: projection(raw, season, 0, "appliedAverage"),
    ...(actual === null ? {} : { actual }),
  };
}

/** A free agents entry's `status` and `waiverProcessDate`, each left out when odd. */
function availability(entry: Json): { status?: string; waiverProcessDate?: number } {
  const { status, waiverProcessDate } = entry;
  const when = int(waiverProcessDate);
  return {
    ...(typeof status === "string" ? { status: status.slice(0, 20) } : {}),
    ...(when !== null && when >= 0 && when <= 4_102_444_800_000 ? { waiverProcessDate: when } : {}),
  };
}

function slotCounts(settings: Json): Record<string, number> {
  const rosterSettings = isRecord(settings.rosterSettings) ? settings.rosterSettings : {};
  const counts = isRecord(rosterSettings.lineupSlotCounts) ? rosterSettings.lineupSlotCounts : {};
  const out: Record<string, number> = {};
  for (const [slot, count] of Object.entries(counts).slice(0, 40)) {
    const n = int(count);
    if (/^\d{1,2}$/.test(slot) && n !== null && n >= 0 && n <= 20) out[slot] = n;
  }
  return out;
}

/** `{ name }` from `settings.name`, or nothing: whole characters, at most 100. */
export function leagueName(settings: Json): { name?: string } {
  const given = typeof settings.name === "string" ? settings.name.trim() : "";
  const name = Array.from(given).slice(0, 100).join("").trim();
  return name === "" ? {} : { name };
}

export function keeperCount(settings: Json): { keeperCount?: number } {
  const draft = isRecord(settings.draftSettings) ? settings.draftSettings : {};
  const count = int(draft.keeperCount);
  return count !== null && count >= 0 && count <= 100 ? { keeperCount: count } : {};
}

/** ESPN's name for each team: `name`, else "location nickname", cut at 60. */
export function teamNames(league: unknown): { id: number; name: string }[] {
  const out: { id: number; name: string }[] = [];
  for (const team of (isRecord(league) ? list(league.teams) : []).slice(0, 32)) {
    if (!isRecord(team)) continue;
    const id = int(team.id);
    if (id === null) continue;
    const given = typeof team.name === "string" ? team.name.trim() : "";
    const place = typeof team.location === "string" ? team.location.trim() : "";
    const nick = typeof team.nickname === "string" ? team.nickname.trim() : "";
    const name = (given !== "" ? given : `${place} ${nick}`.trim()).slice(0, 60);
    if (name !== "") out.push({ id, name });
  }
  return out;
}

/** The team's record so far from ESPN's `record.overall`; fields it lacks are left out. */
export function recordOf(
  team: Json,
): Partial<Pick<SnapshotTeam, "wins" | "losses" | "ties" | "pointsFor">> {
  const record = isRecord(team.record) && isRecord(team.record.overall) ? team.record.overall : {};
  const out: { wins?: number; losses?: number; ties?: number; pointsFor?: number } = {};
  for (const key of ["wins", "losses", "ties"] as const) {
    const n = int(record[key]);
    if (n !== null && n >= 0 && n <= 30) out[key] = n;
  }
  const points = record.pointsFor;
  if (typeof points === "number" && Number.isFinite(points) && points >= 0 && points <= 100_000) {
    out.pointsFor = Math.round(points * 100) / 100;
  }
  return out;
}

/** The regular season's length and playoff teams from `settings.scheduleSettings`. */
export function seasonShape(settings: Json): {
  regularWeeks: number | null;
  playoffTeams: number | null;
} {
  const schedule = isRecord(settings.scheduleSettings) ? settings.scheduleSettings : {};
  const matchups = int(schedule.matchupPeriodCount);
  // ESPN counts matchups; with two-week ones the season ends with the last one's last week.
  const weeks =
    matchups !== null && longMatchup(schedule, matchups)
      ? lastWeekOf(settings, matchups)
      : matchups;
  const teams = int(schedule.playoffTeamCount);
  return {
    regularWeeks: weeks !== null && weeks >= 1 && weeks <= 18 ? weeks : null,
    playoffTeams: teams !== null && teams >= 0 && teams <= 16 ? teams : null,
  };
}

function longMatchup(schedule: Json, regular: number): boolean {
  const periods = isRecord(schedule.matchupPeriods) ? schedule.matchupPeriods : {};
  return Object.entries(periods).some(
    ([matchup, weeks]) => Number(matchup) <= regular && list(weeks).length > 1,
  );
}

/** This matchup: the other team in the person's game and the NFL weeks it lasts.
 * `schedule` is the `?view=mStandings` answer; nothing is returned for what can't be
 * read (a bye has no opponent). */
export function matchupOf(
  league: Json,
  schedule: unknown,
  teamId: number,
): Pick<WaiverSnapshot, "opponentTeamId" | "matchupWeeks" | "games"> {
  const status = isRecord(league.status) ? league.status : {};
  const period = int(status.currentMatchupPeriod);
  if (period === null) return {};
  const weeks = matchupWeeks(league, period);
  const games = gamesIn(schedule, period);
  const other = opponentIn(schedule, period, teamId);
  return {
    ...(weeks === null ? {} : { matchupWeeks: weeks }),
    ...(other === null ? {} : { opponentTeamId: other }),
    ...(games.length === 0 ? {} : { games }),
  };
}

/** More than any league plays in one matchup (the server takes no more). */
const MAX_GAMES = 32;

function matchupWeeks(league: Json, period: number): number | null {
  const settings = isRecord(league.settings) ? league.settings : {};
  const shape = isRecord(settings.scheduleSettings) ? settings.scheduleSettings : {};
  const periods = isRecord(shape.matchupPeriods) ? shape.matchupPeriods : {};
  const weeks = list(periods[String(period)]).length;
  return weeks >= 1 && weeks <= 18 ? weeks : null;
}

/** The matchup's games with a team on both sides; a bye has one. */
function gamesIn(schedule: unknown, period: number): [number, number][] {
  const games: [number, number][] = [];
  for (const game of list(isRecord(schedule) ? schedule.schedule : null).slice(0, 1000)) {
    if (!isRecord(game) || game.matchupPeriodId !== period) continue;
    const home = isRecord(game.home) ? int(game.home.teamId) : null;
    const away = isRecord(game.away) ? int(game.away.teamId) : null;
    if (home !== null && away !== null && games.length < MAX_GAMES) games.push([home, away]);
  }
  return games;
}

function opponentIn(schedule: unknown, period: number, teamId: number): number | null {
  for (const game of list(isRecord(schedule) ? schedule.schedule : null).slice(0, 1000)) {
    if (!isRecord(game) || game.matchupPeriodId !== period) continue;
    const home = isRecord(game.home) ? int(game.home.teamId) : null;
    const away = isRecord(game.away) ? int(game.away.teamId) : null;
    if (home === teamId) return away;
    if (away === teamId) return home;
  }
  return null;
}

/** `status.finalScoringPeriod`: the fantasy season's last week, or null. */
export function finalPeriod(league: Json): number | null {
  return statusWeek(league, "finalScoringPeriod");
}

/** A week number from `status`, or null. */
function statusWeek(league: Json, key: string): number | null {
  const status = isRecord(league.status) ? league.status : {};
  const period = int(status[key]);
  return period !== null && period >= 1 && period <= 25 ? period : null;
}

function scoringType(settings: Json): string | null {
  const scoring = isRecord(settings.scoringSettings) ? settings.scoringSettings : {};
  return typeof scoring.scoringType === "string" ? scoring.scoringType.slice(0, 40) : null;
}

/** ESPN's limit on scoring rules (the server's). */
const MAX_SCORING_ITEMS = 400;

function scoringItems(settings: Json): ScoringItem[] {
  const scoring = isRecord(settings.scoringSettings) ? settings.scoringSettings : {};
  return list(scoring.scoringItems)
    .slice(0, MAX_SCORING_ITEMS)
    .flatMap((raw) => {
      if (!isRecord(raw)) return [];
      const statId = int(raw.statId);
      const points = raw.points;
      if (statId === null || statId < 0 || !isPoints(points)) return [];
      const overrides = Object.entries(isRecord(raw.pointsOverrides) ? raw.pointsOverrides : {})
        .filter(
          (entry): entry is [string, number] => /^\d{1,3}$/.test(entry[0]) && isPoints(entry[1]),
        )
        .slice(0, 40);
      const item = { statId, points };
      return overrides.length === 0
        ? [item]
        : [{ ...item, pointsOverrides: Object.fromEntries(overrides) }];
    });
}

function isPoints(value: unknown): value is number {
  return typeof value === "number" && Math.abs(value) <= 10_000;
}

function leagueType(league: Json): number | null {
  const status = isRecord(league.status) ? league.status : {};
  const type = int(status.createdAsLeagueType);
  return type !== null && type >= 0 && type <= 100 ? type : null;
}

/** Whether ESPN says the league has drafted (`draftDetail.drafted`); null when it
 * doesn't say either way. */
export function draftedOf(league: unknown): boolean | null {
  const detail = isRecord(league) && isRecord(league.draftDetail) ? league.draftDetail : {};
  return typeof detail.drafted === "boolean" ? detail.drafted : null;
}

/** ESPN's FAAB counter may go this far either way (the server's limit). */
const MAX_SPENT = 100_000;

/** The team's FAAB counter, or null. */
function spentOf(team: Json): number | null {
  const counter = isRecord(team.transactionCounter) ? team.transactionCounter : {};
  const spent = int(counter.acquisitionBudgetSpent);
  return spent === null ? null : Math.min(MAX_SPENT, Math.max(-MAX_SPENT, spent));
}

/** The last scoring period of a matchup period (`scheduleSettings.matchupPeriods`),
 * or the matchup period itself when the league doesn't say. */
function lastWeekOf(settings: Json, matchupPeriod: number): number {
  const schedule = isRecord(settings.scheduleSettings) ? settings.scheduleSettings : {};
  const periods = isRecord(schedule.matchupPeriods) ? schedule.matchupPeriods : {};
  const weeks = list(periods[String(matchupPeriod)]).map(int);
  const last = Math.max(0, ...weeks.filter((w): w is number => w !== null));
  return last >= 1 ? last : matchupPeriod;
}

/** When the team was knocked out: a week, 0 while still in, null when ESPN doesn't
 * say. `period`: the current week (stands in when ESPN names no week). */
function eliminatedInWeek(team: Json, settings: Json, period: number): number | null {
  const matchup = int(team.eliminationMatchupPeriod);
  if (matchup !== null && matchup >= 1 && matchup <= 25) {
    return Math.min(25, lastWeekOf(settings, matchup));
  }
  if (team.eliminated === true) return Math.max(1, period - 1);
  return matchup === 0 || team.eliminated === false ? 0 : null;
}

/** The guillotine facts of one team; fields ESPN lacks are left out. */
function standingOf(
  team: Json,
  settings: Json,
  period: number,
): Partial<Pick<SnapshotTeam, "faabSpent" | "waiverRank" | "eliminatedInWeek">> {
  const out: { faabSpent?: number; waiverRank?: number; eliminatedInWeek?: number } = {};
  const spent = spentOf(team);
  if (spent !== null) out.faabSpent = spent;
  const rank = int(team.waiverRank);
  if (rank !== null && rank >= 1 && rank <= 32) out.waiverRank = rank;
  const week = eliminatedInWeek(team, settings, period);
  if (week !== null) out.eliminatedInWeek = week;
  return out;
}

/** `settings.tradeSettings.deadlineDate` (epoch ms), or null. */
export function tradeDeadline(settings: Json): number | null {
  const trade = isRecord(settings.tradeSettings) ? settings.tradeSettings : {};
  const at = int(trade.deadlineDate);
  // Outside 2000 to 2100 is not a date (0: none).
  return at !== null && at >= 946_684_800_000 && at <= 4_102_444_800_000 ? at : null;
}

interface Teams {
  readonly teams: WaiverSnapshot["teams"];
  readonly players: Map<number, SnapshotPlayer>;
  readonly faabSpent: number;
}

/** One team's players, with who is in an IR slot, who is in a starting one, and whose
 * roster spot ESPN has locked. */
function rosterOf(team: Json, season: number, period: number) {
  const players: SnapshotPlayer[] = [];
  const reserve: number[] = [];
  const starters: number[] = [];
  const locked: number[] = [];
  for (const entry of (isRecord(team.roster) ? list(team.roster.entries) : []).slice(0, 60)) {
    const pool = isRecord(entry) && isRecord(entry.playerPoolEntry) ? entry.playerPoolEntry : {};
    const player = playerFrom(pool.player, season, period);
    if (player === null) continue;
    players.push(player);
    if (pool.rosterLocked === true) locked.push(player.id);
    const slot = int((entry as Json).lineupSlotId);
    if (slot === IR_SLOT) reserve.push(player.id);
    else if (slot !== null && slot !== BENCH_SLOT) starters.push(player.id);
  }
  return { players, reserve, starters, locked };
}

/** Every team's roster (IR slots marked) and the players on them. */
function teamsFrom(league: Json, teamId: number, season: number, period: number): Teams {
  const players = new Map<number, SnapshotPlayer>();
  const settings = isRecord(league.settings) ? league.settings : {};
  const teams: WaiverSnapshot["teams"] = [];
  let faabSpent = 0;
  for (const team of list(league.teams).slice(0, 32)) {
    const id = isRecord(team) ? int(team.id) : null;
    if (id === null || !isRecord(team)) continue;
    const roster = rosterOf(team, season, period);
    const locked = id === teamId ? new Set(roster.locked) : null;
    for (const player of roster.players) {
      players.set(player.id, locked?.has(player.id) ? { ...player, rosterLocked: true } : player);
    }
    const ids = roster.players.map((p) => p.id);
    const { reserve, starters } = roster;
    const standing = standingOf(team, settings, period);
    teams.push({ id, players: ids, reserve, starters, ...recordOf(team), ...standing });
    if (id === teamId) faabSpent = standing.faabSpent ?? 0;
  }
  return { teams, players, faabSpent };
}

const MAX_POSITIONS = 40;
const MAX_AT_POSITION = 30;
const MAX_MINIMUM_BID = 100_000;

/**
 * The snapshot the server reads, from the league answer (`leagueViewsUrl`) and the
 * free agents answer (`freeAgentsRequest`), or a reason it can't be made.
 */
export function waiverSnapshot(
  league: unknown,
  freeAgents: unknown,
  teamId: number,
  season: number,
  schedule: unknown = null,
): { snapshot: WaiverSnapshot } | { problem: string } {
  const period = currentPeriod(league);
  if (!isRecord(league) || period === null) return { problem: "no current week in the league" };
  const settings = isRecord(league.settings) ? league.settings : {};
  const { teams, players, faabSpent } = teamsFrom(league, teamId, season, period);
  if (!teams.some((t) => t.id === teamId)) return { problem: "your team isn't in the league" };
  const entries = isRecord(freeAgents) ? list(freeAgents.players) : [];
  for (const entry of entries.slice(0, 2 * FREE_AGENTS)) {
    if (!isRecord(entry)) continue;
    const player = playerFrom(entry.player, season, period);
    if (player !== null && !players.has(player.id)) {
      players.set(player.id, { ...player, ...availability(entry) });
    }
  }
  const acquisition = isRecord(settings.acquisitionSettings) ? settings.acquisitionSettings : {};
  const budget = int(acquisition.acquisitionBudget);
  const faab = acquisition.isUsingAcquisitionBudget === true && budget !== null && budget >= 0;
  return {
    snapshot: {
      season,
      ...leagueName(settings),
      ...keeperCount(settings),
      period,
      teamId,
      lineupSlotCounts: slotCounts(settings),
      faabBudget: faab ? budget : null,
      faabSpent,
      ...pickupRules(settings),
      teams: withPictures(withNames(teams, teamNames(league)), league),
      // Rostered players went in first, so a cut only ever drops free agents.
      players: [...players.values()].slice(0, MAX_SNAPSHOT_PLAYERS),
      ...seasonShape(settings),
      ...matchupOf(league, schedule, teamId),
      finalScoringPeriod: finalPeriod(league),
      firstScoringPeriod: statusWeek(league, "firstScoringPeriod"),
      scoringType: scoringType(settings),
      scoringItems: scoringItems(settings),
      leagueType: leagueType(league),
      drafted: draftedOf(league),
      tradeDeadline: tradeDeadline(settings),
      lineup: startingLineup(league, teamId),
      actuals: true,
    },
  };
}

/** Each team's `logo`, only when it is on ESPN's own picture servers. */
function withPictures(teams: SnapshotTeam[], league: Json): SnapshotTeam[] {
  const logos = new Map<number, string>();
  for (const team of list(league.teams).slice(0, 32)) {
    if (!isRecord(team)) continue;
    const id = int(team.id);
    const logo = espnPicture(team.logo);
    if (id !== null && logo !== null) logos.set(id, logo);
  }
  return teams.map((t) => {
    const logo = logos.get(t.id);
    return logo === undefined ? t : { ...t, logo };
  });
}

/** The most players the league allows at a position (by ESPN's position number) and its
 * smallest bid, when the league sets them. ESPN writes -1 or 0 for "no limit". */
function pickupRules(settings: Json): {
  positionLimits?: Record<string, number>;
  minimumBid?: number;
} {
  const roster = isRecord(settings.rosterSettings) ? settings.rosterSettings : {};
  const acquisition = isRecord(settings.acquisitionSettings) ? settings.acquisitionSettings : {};
  const limits = isRecord(roster.positionLimits) ? roster.positionLimits : {};
  const positionLimits: Record<string, number> = {};
  for (const [position, value] of Object.entries(limits).slice(0, MAX_POSITIONS)) {
    const most = int(value);
    if (/^\d{1,3}$/.test(position) && most !== null && most >= 1 && most <= MAX_AT_POSITION) {
      positionLimits[position] = most;
    }
  }
  const bid = int(acquisition.minimumBid);
  return {
    ...(Object.keys(positionLimits).length > 0 ? { positionLimits } : {}),
    ...(bid !== null && bid >= 0 && bid <= MAX_MINIMUM_BID ? { minimumBid: bid } : {}),
  };
}

function withNames(teams: SnapshotTeam[], names: { id: number; name: string }[]): SnapshotTeam[] {
  const byId = new Map(names.map((n) => [n.id, n.name]));
  return teams.map((t) => {
    const name = byId.get(t.id);
    return name === undefined ? t : { ...t, name };
  });
}
