/**
 * ESPN's draft room, as the extension reads it: which socket lines may leave the
 * page, the league address in the room's URL, and the league and player JSON cut
 * down to what the server needs.
 *
 * Nothing here talks to anything. The page script (`espn-tap.ts`), the content
 * script (`espn-capture.ts`) and the worker (`espn-relay.ts`) use these, and the
 * tests check them on their own.
 */

/** The socket lines the server reads. Everything else stays in the browser, above
 * all `TOKEN` (the person's account id and a join code), `JOINED` and `LEFT`.
 * `NOMINATION`, `BID` and `SOLD` are an auction room's: who puts a player up, each
 * bid, and each sale with its price (an auction room sends no `SELECTED`). */
export const FORWARDED = new Set([
  "SELECTED",
  "SELECTING",
  "CLOCK",
  "STATE",
  "AUTODRAFT",
  "INIT",
  "NOMINATION",
  "BID",
  "SOLD",
]);

/** How many words of a line are forwarded, for lines the server reads only the start
 * of: whatever ESPN appends (the picker's member id on the user's own picks) stays in
 * the page. `SELECTED <team> <player> <slot>`, `SOLD <team> <player> <slot> <price>`,
 * `BID <team> <player> <amount> <timer> <left>`, `NOMINATION <team> <millis>`,
 * `CLOCK <phase> <millis> <team> <player> <bid>` (an auction's bid clock; shorter
 * otherwise). */
export const KEPT_WORDS: Readonly<Record<string, number>> = {
  SELECTED: 4,
  CLOCK: 6,
  SOLD: 5,
  BID: 6,
  NOMINATION: 3,
};

/** Lines that change the board or the block: passed on at once, not held for a batch. */
const URGENT = /^(SELECTED|SOLD|NOMINATION|BID)\s/i;

export function isUrgent(line: string): boolean {
  return URGENT.test(line);
}

/** The server reads lines up to this long; an INIT is tens of KB. */
export const MAX_LINE_CHARS = 262_144;

/** The draft room's own socket, and nothing else in the page. */
export function isDraftSocket(url: unknown, base: string): boolean {
  try {
    const parsed = new URL(String(url), base);
    return /(^|\.)fantasydraft\.espn\.com$/i.test(parsed.hostname);
  } catch {
    return false;
  }
}

/** One socket message's lines that may leave the page, cut to what is read (see
 * `KEPT_WORDS`). */
export function forwardable(data: unknown): string[] {
  if (typeof data !== "string") return [];
  const out: string[] = [];
  for (const raw of data.split("\n")) {
    const line = raw.trim();
    if (line === "" || line.length > MAX_LINE_CHARS) continue;
    const words = line.split(/\s+/);
    const command = (words[0] ?? "").toUpperCase();
    if (!FORWARDED.has(command)) continue;
    const kept = KEPT_WORDS[command];
    out.push(kept === undefined ? line : words.slice(0, kept).join(" "));
  }
  return out;
}

export interface DraftRoom {
  readonly leagueId: string;
  readonly season: string;
  /** The person's own team, when the room's address names it. */
  readonly teamId: number | null;
}

/** The league a draft-room address is for, or null for any other page. ESPN puts it
 * in the query string (`/football/draft?leagueId=..&seasonId=..&teamId=..`). */
export function draftRoomFromUrl(href: string, today: Date = new Date()): DraftRoom | null {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (url.hostname !== "fantasy.espn.com" || !/^\/football\/draft\/?$/i.test(url.pathname)) {
    return null;
  }
  const query = url.searchParams;
  const leagueId = query.get("leagueId") ?? query.get("leagueid");
  if (leagueId === null || !/^\d{1,12}$/.test(leagueId)) return null;
  const seasonText = query.get("seasonId") ?? query.get("season");
  // ESPN's football season is named for the year it starts in; a draft in January to
  // June is unusual, so the current year is the right guess without one.
  const season =
    seasonText !== null && /^\d{4}$/.test(seasonText) ? seasonText : String(today.getUTCFullYear());
  const teamText = query.get("teamId");
  const teamId = teamText !== null && /^\d{1,2}$/.test(teamText) ? Number(teamText) : null;
  return { leagueId, season, teamId: teamId !== null && teamId >= 1 ? teamId : null };
}

const READS = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons";

/** Where the league is read from: settings, teams and the draft's board. */
export function leagueUrl(room: DraftRoom): string {
  return (
    `${READS}/${room.season}/segments/0/leagues/${room.leagueId}` +
    "?view=mSettings&view=mTeam&view=mDraftDetail"
  );
}

/** Where ESPN's own draft rankings are read from: the public ranking of every kind of
 * league (`STANDARD`, `PPR`, `SUPERFLEX`), the order a draft room lists players in and
 * its autodraft drafts from. It needs no login. Ask with {@link RANKINGS_FILTER}. */
export function rankingsUrl(room: DraftRoom): string {
  return `${READS}/${room.season}/segments/0/leaguedefaults/3?view=kona_player_info`;
}

/** The best {@link RANKINGS_LIMIT} players by ESPN's PPR rank. */
export const RANKINGS_LIMIT = 500;

/** The ESPN stat id of a player's projection for the whole season (`10<season>`). */
export function seasonProjectionId(season: string): string {
  return `10${season}`;
}

/** The rankings request. Each player carries only ESPN's whole-season projection
 * (stat id `10<season>`) instead of every source's stats, which keeps the answer
 * near 10 MB instead of 25 MB. The projection is only kept as a dated copy for
 * later measurement (docs/CAPTURES.md); nothing in a draft uses it. */
export function rankingsFilter(season: string): string {
  return JSON.stringify({
    players: {
      limit: RANKINGS_LIMIT,
      sortDraftRanks: { sortPriority: 100, sortAsc: true, value: "PPR" },
      filterStatsForTopScoringPeriodIds: {
        value: 1,
        additionalValue: [seasonProjectionId(season)],
      },
    },
  });
}

/** Where ESPN's list of players is read from (id, name, position, team). */
export function playersUrl(room: DraftRoom): string {
  return `${READS}/${room.season}/players?view=players_wl`;
}

export type Json = Record<string, unknown>;

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function pick(source: unknown, keys: readonly string[]): Json {
  const out: Json = {};
  if (!isObject(source)) return out;
  for (const key of keys) if (key in source) out[key] = source[key];
  return out;
}

const SETTINGS_KEYS = ["name", "size"] as const;
const DRAFT_KEYS = [
  "type",
  "pickOrder",
  "timePerSelection",
  "auctionBudget",
  "keeperCount",
  "date",
  "leagueSubType",
] as const;
const ROSTER_KEYS = ["lineupSlotCounts", "positionLimits"] as const;
/** How the season runs: regular weeks and playoffs, for the draft report's odds. */
const SCHEDULE_KEYS = [
  "matchupPeriodCount",
  "matchupPeriodLength",
  "playoffTeamCount",
  "playoffMatchupPeriodLength",
  "variablePlayoffMatchupPeriodLength",
  "playoffMatchupPeriodLengthByRound",
  "playoffReseed",
] as const;
const TEAM_KEYS = ["id", "abbrev", "name", "location", "nickname", "divisionId"] as const;
const PICK_KEYS = [
  "overallPickNumber",
  "roundId",
  "roundPickNumber",
  "teamId",
  "playerId",
  "keeper",
  "reservedForKeeper",
  "bidAmount",
  "autoDraftTypeId",
] as const;
const PLAYER_KEYS = ["id", "fullName", "defaultPositionId", "proTeamId"] as const;

/** A team as the server reads it. Who owns it stays in the page; only whether
 * anybody does is sent (`hasOwner`), which in a mock tells the computer's teams from
 * people's: there a team nobody joined has neither `owners` nor `primaryOwner`. */
function teamForServer(team: unknown): Json {
  const out = pick(team, TEAM_KEYS);
  if (!isObject(team)) return out;
  const owners = Array.isArray(team.owners) ? team.owners.length : 0;
  const primary = typeof team.primaryOwner === "string" && team.primaryOwner !== "";
  out.hasOwner = owners > 0 || primary;
  return out;
}

/**
 * The league JSON with only what the server reads. Account ids (team `owners`,
 * `members`, a pick's `memberId`) and everything else are left behind; each team gets
 * its owner key from `ownerKeys` instead (see {@link ownerKey}), when there is one.
 */
export function leagueForServer(
  league: unknown,
  ownerKeys: ReadonlyMap<number, string> = new Map(),
): Json {
  if (!isObject(league)) return {};
  const settings = isObject(league.settings) ? league.settings : {};
  const scoring = isObject(settings.scoringSettings) ? settings.scoringSettings : {};
  const items = Array.isArray(scoring.scoringItems) ? scoring.scoringItems : [];
  const teams = Array.isArray(league.teams) ? league.teams : [];
  const detail = isObject(league.draftDetail) ? league.draftDetail : {};
  const picks = Array.isArray(detail.picks) ? detail.picks : [];
  return {
    id: league.id,
    seasonId: league.seasonId,
    settings: {
      ...pick(settings, SETTINGS_KEYS),
      draftSettings: pick(settings.draftSettings, DRAFT_KEYS),
      rosterSettings: pick(settings.rosterSettings, ROSTER_KEYS),
      scheduleSettings: pick(settings.scheduleSettings, SCHEDULE_KEYS),
      scoringSettings: {
        ...pick(scoring, ["scoringEnhancementType"]),
        scoringItems: items
          .slice(0, 400)
          .map((item) => pick(item, ["statId", "points", "pointsOverrides"])),
      },
    },
    teams: teams.slice(0, 64).map((team) => {
      const kept = teamForServer(team);
      const key = Number.isInteger(kept.id) ? ownerKeys.get(kept.id as number) : undefined;
      return key === undefined ? kept : { ...kept, ownerKey: key };
    }),
    draftDetail: {
      ...pick(detail, ["drafted", "inProgress"]),
      picks: picks.slice(0, 6400).map((p) => pick(p, PICK_KEYS)),
    },
  };
}

const MAX_PLAYERS = 6000;
const MAX_STAT_LINE = 120;

function finite(value: unknown, low: number, high: number): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= low && value <= high
    ? Math.round(value * 1000) / 1000
    : null;
}

/** ESPN's average draft position, average auction price, auction value by rank kind and
 * whole-season projection of one player, for the dated copy of ESPN's numbers. Anything
 * missing or odd is left out. An average draft position of exactly 170 for a player is
 * ESPN's "no data" and is left out too (docs/CAPTURES.md). */
function numbersOf(player: Json, season: string | null): Json {
  const out: Json = {};
  const ownership = isObject(player.ownership) ? player.ownership : {};
  const adp = finite(ownership.averageDraftPosition, 0.01, 5000);
  if (adp !== null && adp !== 170) out.adp = adp;
  const price = finite(ownership.auctionValueAverage, 0.01, 1000);
  if (price !== null) out.auctionAverage = price;
  const values = auctionValuesOf(player.draftRanksByRankType);
  if (Object.keys(values).length > 0) out.auctionValues = values;
  const projection = season === null ? null : projectionOf(player.stats, season);
  if (projection !== null) out.seasonProjection = projection;
  return out;
}

function auctionValuesOf(byType: unknown): Record<string, number> {
  const values: Record<string, number> = {};
  for (const [kind, value] of Object.entries(isObject(byType) ? byType : {}).slice(0, 16)) {
    const worth = isObject(value) ? finite(value.auctionValue, 0, 1000) : null;
    if (/^[A-Z_]{1,24}$/.test(kind) && worth !== null) values[kind] = worth;
  }
  return values;
}

/** The whole-season projection (stat id `10<season>`) of a player's `stats`: the
 * total points and the stat line by ESPN stat id; `null` when there is none. */
function projectionOf(stats: unknown, season: string): Json | null {
  const id = seasonProjectionId(season);
  const entry = (Array.isArray(stats) ? (stats as unknown[]) : [])
    .slice(0, 40)
    .find((stat) => isObject(stat) && String(stat.id) === id);
  if (!isObject(entry)) return null;
  const projection: Json = {};
  const total = finite(entry.appliedTotal, -1000, 10000);
  if (total !== null) projection.total = total;
  const line: Record<string, number> = {};
  for (const [key, value] of Object.entries(isObject(entry.stats) ? entry.stats : {}).slice(
    0,
    MAX_STAT_LINE,
  )) {
    const number = finite(value, -10000, 100000);
    if (/^\d{1,4}$/.test(key) && number !== null) line[key] = number;
  }
  if (Object.keys(line).length > 0) projection.stats = line;
  return Object.keys(projection).length > 0 ? projection : null;
}

const NUMBER_KEYS = ["adp", "auctionAverage", "auctionValues", "seasonProjection"] as const;

/** Whole ranks of known-looking kinds from a player's `draftRanksByRankType`. */
function ranksOf(byType: unknown): Record<string, number> {
  const ranks: Record<string, number> = {};
  for (const [kind, value] of Object.entries(isObject(byType) ? byType : {}).slice(0, 16)) {
    const rank = isObject(value) ? value.rank : undefined;
    if (/^[A-Z_]{1,24}$/.test(kind) && Number.isInteger(rank) && (rank as number) >= 1) {
      ranks[kind] = rank as number;
    }
  }
  return ranks;
}

/** Each player's ESPN draft rank by rank type, from the rankings answer
 * (`{players: [{player: {id, draftRanksByRankType: {PPR: {rank}}}}]}`), with what the
 * player list carries about him (he may be missing from it).
 * `season` (null: no season projection is read). */
export function rankingsFrom(answer: unknown, season: string | null = null): Map<number, Json> {
  const out = new Map<number, Json>();
  const entries = isObject(answer) && Array.isArray(answer.players) ? answer.players : [];
  for (const entry of (entries as unknown[]).slice(0, 2 * RANKINGS_LIMIT)) {
    const player = isObject(entry) && isObject(entry.player) ? entry.player : null;
    if (player === null || !Number.isInteger(player.id)) continue;
    const ranks = ranksOf(player.draftRanksByRankType);
    if (Object.keys(ranks).length === 0) continue;
    out.set(player.id as number, {
      ...pick(player, PLAYER_KEYS),
      draftRanks: ranks,
      ...numbersOf(player, season),
    });
  }
  return out;
}

/** ESPN's player list cut to id, name, position and team (at most 6,000), each
 * player's draft ranks added from `rankings` (and ranked players the list lacks). */
export function playersForServer(
  players: unknown,
  rankings: ReadonlyMap<number, Json> = new Map(),
): Json[] {
  const out: Json[] = [];
  const seen = new Set<number>();
  for (const entry of Array.isArray(players) ? (players as unknown[]) : []) {
    if (out.length >= MAX_PLAYERS) break;
    // `players_wl` lists players directly; other views wrap them as `{player: {...}}`.
    const player = isObject(entry) && isObject(entry.player) ? entry.player : entry;
    if (!isObject(player) || !Number.isInteger(player.id)) continue;
    const id = player.id as number;
    if (seen.has(id)) continue;
    seen.add(id);
    const ranked = rankings.get(id);
    const kept = pick(player, PLAYER_KEYS);
    out.push(
      ranked === undefined
        ? kept
        : { ...kept, draftRanks: ranked.draftRanks, ...pick(ranked, NUMBER_KEYS) },
    );
  }
  for (const [id, ranked] of rankings) {
    if (out.length >= MAX_PLAYERS) break;
    if (!seen.has(id)) out.push(ranked);
  }
  return out;
}

// ------------------------------------------------------------------ past seasons

/** Earlier seasons read for each manager's history. The server weighs a season half as
 * much for every year back, so a fourth adds almost nothing. */
export const MAX_PAST_SEASONS = 3;
/** Players sent with one past season: the drafted ones. */
export const MAX_PAST_PLAYERS = 1000;

/** SHA-256 of a text, as lower-case hex (`crypto.subtle` in the extension). */
export type Digest = (text: string) => Promise<string>;

export const webDigest: Digest = async (text) => {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
};

const OWNER_ID = /^\{[0-9A-Fa-f-]{36}\}$/;

/**
 * A team owner's key: names the same person in every season of one league, so their
 * past drafts can be matched to this season's team, without their ESPN account id
 * (`{GUID}`) ever leaving the page. It is a SHA-256 of the league id and the account
 * id, so it can't be turned back into the id, and differs between leagues.
 */
export async function ownerKey(leagueId: string, owner: string, digest: Digest): Promise<string> {
  const hex = await digest(`ontheclock-espn-owner\n${leagueId}\n${owner.toUpperCase()}`);
  return hex.slice(0, 32);
}

/** Team id -> owner key, from the teams' `primaryOwner` (else their first owner). */
export async function ownerKeys(
  league: unknown,
  leagueId: string,
  digest: Digest,
): Promise<Map<number, string>> {
  const out = new Map<number, string>();
  const teams = isObject(league) && Array.isArray(league.teams) ? league.teams : [];
  for (const team of (teams as unknown[]).slice(0, 64)) {
    if (!isObject(team) || !Number.isInteger(team.id)) continue;
    const owners: unknown[] = Array.isArray(team.owners) ? (team.owners as unknown[]) : [];
    const owner = typeof team.primaryOwner === "string" ? team.primaryOwner : owners[0];
    if (typeof owner !== "string" || !OWNER_ID.test(owner)) continue;
    out.set(team.id as number, await ownerKey(leagueId, owner, digest));
  }
  return out;
}

/** The league's earlier seasons to read, newest first: ESPN lists them in
 * `status.previousSeasons`. */
export function pastSeasons(league: unknown, season: string): string[] {
  const status = isObject(league) && isObject(league.status) ? league.status : {};
  const listed = Array.isArray(status.previousSeasons) ? status.previousSeasons : [];
  const current = Number(season);
  const years = (listed as unknown[]).filter(
    (year): year is number =>
      Number.isInteger(year) && (year as number) >= 2000 && (year as number) < current,
  );
  return [...new Set(years)]
    .sort((a, b) => b - a)
    .slice(0, MAX_PAST_SEASONS)
    .map(String);
}

/** Where one earlier season of the league is read from (the same views as this one). */
export function pastLeagueUrl(room: DraftRoom, season: string): string {
  return leagueUrl({ ...room, season });
}

/** The drafted players' ids of a season's league JSON (at most {@link MAX_PAST_PLAYERS}). */
export function draftedIds(league: unknown): number[] {
  const detail = isObject(league) && isObject(league.draftDetail) ? league.draftDetail : {};
  const picks = Array.isArray(detail.picks) ? detail.picks : [];
  const ids = new Set<number>();
  for (const entry of picks as unknown[]) {
    const id = isObject(entry) ? entry.playerId : undefined;
    if (Number.isInteger(id) && id !== -1 && id !== 0) ids.add(id as number);
    if (ids.size >= MAX_PAST_PLAYERS) break;
  }
  return [...ids];
}

/** Where a past season's drafted players are read from: ESPN's player list for that
 * season, asked for just these ids (`X-Fantasy-Filter`, {@link pastPlayersFilter}). */
export function pastPlayersUrl(season: string): string {
  return `${READS}/${season}/players?view=players_wl`;
}

export function pastPlayersFilter(ids: readonly number[]): string {
  return JSON.stringify({ filterIds: { value: ids } });
}

/** One earlier season as the server takes it: the league cut down like this season's
 * (with owner keys) and the drafted players. */
export function pastSeasonForServer(
  season: string,
  league: unknown,
  players: unknown,
  keys: ReadonlyMap<number, string>,
): Json {
  const drafted = new Set(draftedIds(league));
  const listed = Array.isArray(players) ? (players as unknown[]) : [];
  const wanted = listed.filter((entry) => {
    const player = isObject(entry) && isObject(entry.player) ? entry.player : entry;
    return isObject(player) && drafted.has(player.id as number);
  });
  return {
    season,
    league: leagueForServer(league, keys),
    players: playersForServer(wanted).slice(0, MAX_PAST_PLAYERS),
  };
}
