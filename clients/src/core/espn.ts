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
 * all `TOKEN` (the person's account id and a join code), `JOINED` and `LEFT`. */
export const FORWARDED = new Set(["SELECTED", "SELECTING", "CLOCK", "STATE", "AUTODRAFT", "INIT"]);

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

/** One socket message's lines that may leave the page, cut to what is read:
 * `SELECTED <team> <player> <slot>` loses the picker's member id that may follow. */
export function forwardable(data: unknown): string[] {
  if (typeof data !== "string") return [];
  const out: string[] = [];
  for (const raw of data.split("\n")) {
    const line = raw.trim();
    if (line === "" || line.length > MAX_LINE_CHARS) continue;
    const words = line.split(/\s+/);
    const command = (words[0] ?? "").toUpperCase();
    if (!FORWARDED.has(command)) continue;
    out.push(command === "SELECTED" ? words.slice(0, 4).join(" ") : line);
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

/** Where ESPN's list of players is read from (id, name, position, team). */
export function playersUrl(room: DraftRoom): string {
  return `${READS}/${room.season}/players?view=players_wl`;
}

type Json = Record<string, unknown>;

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
] as const;
const ROSTER_KEYS = ["lineupSlotCounts", "positionLimits"] as const;
const TEAM_KEYS = ["id", "abbrev", "name", "location", "nickname"] as const;
const PICK_KEYS = [
  "overallPickNumber",
  "roundId",
  "roundPickNumber",
  "teamId",
  "playerId",
  "keeper",
  "reservedForKeeper",
  "bidAmount",
] as const;
const PLAYER_KEYS = ["id", "fullName", "defaultPositionId", "proTeamId"] as const;

/**
 * The league JSON with only what the server reads. Account ids (team `owners`,
 * `members`, a pick's `memberId`) and everything else are left behind.
 */
export function leagueForServer(league: unknown): Json {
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
      scoringSettings: {
        scoringItems: items
          .slice(0, 400)
          .map((item) => pick(item, ["statId", "points", "pointsOverrides"])),
      },
    },
    teams: teams.slice(0, 64).map((team) => pick(team, TEAM_KEYS)),
    draftDetail: {
      ...pick(detail, ["drafted", "inProgress"]),
      picks: picks.slice(0, 6400).map((p) => pick(p, PICK_KEYS)),
    },
  };
}

/** ESPN's player list cut to id, name, position and team (at most 6,000). */
export function playersForServer(players: unknown): Json[] {
  if (!Array.isArray(players)) return [];
  const out: Json[] = [];
  for (const entry of players as unknown[]) {
    if (out.length >= 6000) break;
    // `players_wl` lists players directly; other views wrap them as `{player: {...}}`.
    const player = isObject(entry) && isObject(entry.player) ? entry.player : entry;
    if (!isObject(player) || !Number.isInteger(player.id)) continue;
    out.push(pick(player, PLAYER_KEYS));
  }
  return out;
}
