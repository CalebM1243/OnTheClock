/**
 * An ESPN league page, as the extension reads it for the waiver helper: which pages
 * count, where the league and its free agents are read from, and the snapshot the
 * server gets (`POST /api/v1/espn/leagues/{league}/waivers`, docs/WAIVERS.md).
 *
 * The snapshot carries no account ids and no team or manager names: teams are
 * ESPN's team numbers, players their public ids, names, positions, NFL teams, injury
 * status and ESPN's projections. Which team is the person's own is worked out in the
 * page (the account id never leaves it). Shapes were checked on two real leagues on
 * 15 December 2026.
 *
 * Nothing here talks to anything; `espn-league.ts` does, and the tests check these
 * on their own.
 */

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

export const FREE_AGENTS = 100;

/** This period's best free agents and players on waivers, by how widely they are
 * owned, with ESPN's season projection (`10<season>`) and this period's
 * (`11<season><period>`) in the league's scoring. */
export function freeAgentsRequest(
  page: LeaguePage,
  period: number,
): { url: string; filter: string } {
  return {
    url:
      `${READS}/${page.season}/segments/0/leagues/${page.leagueId}` +
      `?view=kona_player_info&scoringPeriodId=${period}`,
    filter: JSON.stringify({
      players: {
        filterStatus: { value: ["FREEAGENT", "WAIVERS"] },
        limit: FREE_AGENTS,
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

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function int(value: unknown): number | null {
  return Number.isInteger(value) ? (value as number) : null;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

/** The league's current scoring period, or null. */
export function currentPeriod(league: unknown): number | null {
  if (!isObject(league)) return null;
  const period = int(league.scoringPeriodId);
  return period !== null && period >= 1 && period <= 25 ? period : null;
}

/** The team whose owners include `accountId` (ESPN's `{GUID}` from the page's own
 * SWID cookie; compared here, never sent), or null. */
export function ownTeam(league: unknown, accountId: string | null): number | null {
  if (accountId === null || !isObject(league)) return null;
  const wanted = accountId.trim().toUpperCase();
  if (!/^\{[0-9A-F-]{36}\}$/.test(wanted)) return null;
  for (const team of list(league.teams).slice(0, 64)) {
    if (!isObject(team)) continue;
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
}

export interface WaiverSnapshot {
  readonly season: number;
  readonly period: number;
  readonly teamId: number;
  readonly lineupSlotCounts: Record<string, number>;
  readonly faabBudget: number | null;
  readonly faabSpent: number;
  readonly teams: { id: number; players: number[]; reserve: number[]; starters: number[] }[];
  readonly players: SnapshotPlayer[];
}

const IR_SLOT = 21;
/** Slots that are not starting seats: punter, head coach, bench, IR, and ESPN's unknown 22. */
const OFF_LINEUP = new Set([18, 19, 20, IR_SLOT, 22]);

/** ESPN's projection in the league's scoring for one period (0: the season). */
function projection(player: Json, season: number, period: number): number | null {
  for (const stat of list(player.stats).slice(0, 40)) {
    if (!isObject(stat)) continue;
    if (stat.seasonId !== season || stat.statSourceId !== 1) continue;
    if (stat.scoringPeriodId !== period || stat.statSplitTypeId !== (period === 0 ? 0 : 1)) {
      continue;
    }
    const total = stat.appliedTotal;
    return typeof total === "number" && Number.isFinite(total)
      ? Math.round(total * 100) / 100
      : null;
  }
  return null;
}

function playerFrom(raw: unknown, season: number, period: number): SnapshotPlayer | null {
  if (!isObject(raw)) return null;
  const id = int(raw.id);
  const position = int(raw.defaultPositionId);
  if (id === null || position === null) return null;
  const name = typeof raw.fullName === "string" ? raw.fullName.slice(0, 80) : String(id);
  const injury = typeof raw.injuryStatus === "string" ? raw.injuryStatus.slice(0, 40) : null;
  return {
    id,
    fullName: name,
    defaultPositionId: position,
    proTeamId: int(raw.proTeamId),
    injuryStatus: injury,
    projected: projection(raw, season, period),
    seasonProjected: projection(raw, season, 0),
  };
}

function slotCounts(settings: Json): Record<string, number> {
  const rosterSettings = isObject(settings.rosterSettings) ? settings.rosterSettings : {};
  const counts = isObject(rosterSettings.lineupSlotCounts) ? rosterSettings.lineupSlotCounts : {};
  const out: Record<string, number> = {};
  for (const [slot, count] of Object.entries(counts).slice(0, 40)) {
    const n = int(count);
    if (/^\d{1,2}$/.test(slot) && n !== null && n >= 0 && n <= 20) out[slot] = n;
  }
  return out;
}

interface Teams {
  readonly teams: WaiverSnapshot["teams"];
  readonly players: Map<number, SnapshotPlayer>;
  readonly faabSpent: number;
}

interface TeamRoster {
  readonly ids: number[];
  readonly reserve: number[];
  readonly starters: number[];
}

/** One team's players, with those in IR and in starting slots marked. */
function rosterOf(
  team: Json,
  season: number,
  period: number,
  players: Map<number, SnapshotPlayer>,
): TeamRoster {
  const out: TeamRoster = { ids: [], reserve: [], starters: [] };
  for (const entry of (isObject(team.roster) ? list(team.roster.entries) : []).slice(0, 60)) {
    const pool = isObject(entry) && isObject(entry.playerPoolEntry) ? entry.playerPoolEntry : {};
    const player = playerFrom(pool.player, season, period);
    if (player === null) continue;
    players.set(player.id, player);
    out.ids.push(player.id);
    const slot = int((entry as Json).lineupSlotId);
    if (slot === IR_SLOT) out.reserve.push(player.id);
    if (slot !== null && !OFF_LINEUP.has(slot)) out.starters.push(player.id);
  }
  return out;
}

/** Every team's roster (IR and starting slots marked) and the players on them. */
function teamsFrom(league: Json, teamId: number, season: number, period: number): Teams {
  const players = new Map<number, SnapshotPlayer>();
  const teams: WaiverSnapshot["teams"] = [];
  let faabSpent = 0;
  for (const team of list(league.teams).slice(0, 32)) {
    const id = isObject(team) ? int(team.id) : null;
    if (id === null || !isObject(team)) continue;
    const { ids, reserve, starters } = rosterOf(team, season, period, players);
    teams.push({ id, players: ids, reserve, starters });
    if (id === teamId) {
      const counter = isObject(team.transactionCounter) ? team.transactionCounter : {};
      faabSpent = Math.max(0, int(counter.acquisitionBudgetSpent) ?? 0);
    }
  }
  return { teams, players, faabSpent };
}

/**
 * The snapshot the server reads, from the league answer (`leagueViewsUrl`) and the
 * free agents answer (`freeAgentsRequest`), or a reason it can't be made.
 */
export function waiverSnapshot(
  league: unknown,
  freeAgents: unknown,
  teamId: number,
  season: number,
): { snapshot: WaiverSnapshot } | { problem: string } {
  const period = currentPeriod(league);
  if (!isObject(league) || period === null) return { problem: "no current week in the league" };
  const settings = isObject(league.settings) ? league.settings : {};
  const { teams, players, faabSpent } = teamsFrom(league, teamId, season, period);
  if (!teams.some((t) => t.id === teamId)) return { problem: "your team isn't in the league" };
  const entries = isObject(freeAgents) ? list(freeAgents.players) : [];
  for (const entry of entries.slice(0, 2 * FREE_AGENTS)) {
    const player = isObject(entry) ? playerFrom(entry.player, season, period) : null;
    if (player !== null && !players.has(player.id)) players.set(player.id, player);
  }
  const acquisition = isObject(settings.acquisitionSettings) ? settings.acquisitionSettings : {};
  const budget = int(acquisition.acquisitionBudget);
  const faab = acquisition.isUsingAcquisitionBudget === true && budget !== null && budget >= 0;
  return {
    snapshot: {
      season,
      period,
      teamId,
      lineupSlotCounts: slotCounts(settings),
      faabBudget: faab ? budget : null,
      faabSpent,
      teams,
      players: [...players.values()],
    },
  };
}
