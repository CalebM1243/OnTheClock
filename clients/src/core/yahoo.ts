/**
 * Yahoo's draft room, as the extension reads it: which socket lines may leave the page,
 * which socket is the draft's, and the addresses the room reads its league from.
 *
 * **Nothing here is recorded yet.** Yahoo's football draft room has not been seen (issue
 * #1133), and an address or a socket host guessed here would be one more thing the
 * extension asks Yahoo for. So {@link YAHOO_ROOM} is empty, {@link yahooEnabled} is false,
 * and the Yahoo scripts do nothing until a recording fills it in. What a recording must
 * supply is listed on {@link YahooRoomConfig}.
 *
 * The one thing that is settled by the server's side of the work (#1134) is which frames
 * the server reads: the first letter of a `|`-separated line, `R P 0 D C u r H X 5`, and
 * nothing else leaves the page.
 */

/** The frame letters the server reads. Everything else stays in the page, above all
 * chat (`E`), presence (`J`, `L`), labels, and what the page itself sends (`8`). */
export const FORWARDED = new Set(["R", "P", "0", "D", "C", "u", "r", "H", "X", "5"]);

/** Of a frame, how many `|` fields are forwarded (the letter is the first), for the
 * frames the server reads only the start of. Others are forwarded whole. */
export const KEPT_FIELDS: Readonly<Record<string, number>> = {
  // `0|pick|player|team|slot|cost`: the server reads all of it.
  "0": 6,
  // `u|pick|team|player`
  u: 4,
  // `D|pick|team|secs`
  D: 4,
  // `C|secs`
  C: 2,
  // `X|n`, `5|team`
  X: 2,
  "5": 2,
};

/** The server reads lines up to this long (a `P` of a whole draft is long). */
export const MAX_LINE_CHARS = 200_000;

/** Lines that change the board: passed on at once, not held for a batch. */
const URGENT = /^(0|P|u|r|R)\|/;
const URGENT_RESET = /^r$/;

export function isUrgent(line: string): boolean {
  return URGENT.test(line) || URGENT_RESET.test(line);
}

/** What a recording of Yahoo's football draft room must supply. */
export interface YahooRoomConfig {
  /** Host names of the page that is the draft room (no scheme, no path). */
  readonly pageHosts: readonly string[];
  /** The draft room's page: its path, and the query keys that name the league, the
   * season and the person's own team. */
  readonly room: {
    readonly path: RegExp;
    readonly leagueKey: string;
    readonly seasonKey: string | null;
    readonly teamKey: string | null;
  } | null;
  /** Host names of the draft room's own socket (and nothing else in the page). */
  readonly socketHosts: readonly string[];
  /** Addresses the room itself reads, with `{league}` and `{season}` in them: the
   * league's settings and teams, and the players. Each is read once when the room
   * opens and once more when the order is set. */
  readonly reads: {
    readonly league: string;
    readonly players: string;
  } | null;
}

/** Empty on purpose: see the top of this file. */
export const YAHOO_ROOM: YahooRoomConfig = {
  pageHosts: [],
  room: null,
  socketHosts: [],
  reads: null,
};

/** Whether a recording has filled the room in. Until it has, nothing reads Yahoo. */
export function yahooEnabled(config: YahooRoomConfig = YAHOO_ROOM): boolean {
  return (
    config.pageHosts.length > 0 &&
    config.room !== null &&
    config.socketHosts.length > 0 &&
    config.reads !== null
  );
}

/** The draft room's own socket, and nothing else in the page. */
export function isDraftSocket(
  url: unknown,
  base: string,
  config: YahooRoomConfig = YAHOO_ROOM,
): boolean {
  if (config.socketHosts.length === 0) return false;
  try {
    const host = new URL(String(url), base).hostname.toLowerCase();
    return config.socketHosts.some((h) => host === h || host.endsWith(`.${h}`));
  } catch {
    return false;
  }
}

/** One socket message's lines that may leave the page, cut to what is read. A message
 * may carry several lines, split on a newline; a line's first field is its letter. */
export function forwardable(data: unknown): string[] {
  if (typeof data !== "string") return [];
  const out: string[] = [];
  for (const raw of data.split("\n")) {
    const line = raw.trim();
    if (line === "" || line.length > MAX_LINE_CHARS) continue;
    const fields = line.split("|");
    const letter = fields[0] ?? "";
    if (!FORWARDED.has(letter)) continue;
    if (letter === "H") {
      // Only the status is read: `H|S|...|<status>`; the rest stays in the page.
      if (fields[1] === "S" && fields.length >= 3) out.push(`H|S|${fields.at(-1) ?? ""}`);
      continue;
    }
    const kept = KEPT_FIELDS[letter];
    out.push(kept === undefined ? line : fields.slice(0, kept).join("|"));
  }
  return out;
}

export interface YahooRoom {
  readonly leagueId: string;
  readonly season: string;
  readonly teamId: number | null;
}

function param(url: URL, key: string | null, pattern: RegExp): string | null {
  const value = key === null ? null : url.searchParams.get(key);
  return value !== null && pattern.test(value) ? value : null;
}

/** The league a draft-room address is for, or null for any other page (and for every
 * page while the config is empty). */
export function draftRoomFromUrl(
  href: string,
  today: Date = new Date(),
  config: YahooRoomConfig = YAHOO_ROOM,
): YahooRoom | null {
  const room = config.room;
  if (room === null || config.pageHosts.length === 0) return null;
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (!config.pageHosts.includes(url.hostname.toLowerCase()) || !room.path.test(url.pathname)) {
    return null;
  }
  const leagueId = param(url, room.leagueKey, /^\d{1,12}$/);
  if (leagueId === null) return null;
  const season = param(url, room.seasonKey, /^\d{4}$/) ?? String(today.getUTCFullYear());
  const team = Number(param(url, room.teamKey, /^\d{1,3}$/) ?? 0);
  return { leagueId, season, teamId: team >= 1 ? team : null };
}

/** An address of {@link YahooRoomConfig.reads} for a room, or null while not set. */
export function readUrl(
  kind: "league" | "players",
  room: YahooRoom,
  config: YahooRoomConfig = YAHOO_ROOM,
): string | null {
  const template = config.reads?.[kind];
  if (template === undefined) return null;
  return template
    .replaceAll("{league}", encodeURIComponent(room.leagueId))
    .replaceAll("{season}", encodeURIComponent(room.season));
}

type Json = Record<string, unknown>;

function isJson(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function pick(source: Json, keys: readonly string[]): Json {
  const out: Json = {};
  for (const key of keys) {
    const value = source[key];
    if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
      out[key] = typeof value === "string" ? value.slice(0, 120) : value;
    }
  }
  return out;
}

function list(value: unknown, max: number): Json[] {
  return Array.isArray(value) ? value.filter(isJson).slice(0, max) : [];
}

/** The league as the server reads it (`adapters/yahoo/schemas.py`): only the fields it
 * names, so no manager name, email or account id can leave the browser with it. Which
 * address the league is read from, and how it fills these fields in a football league,
 * is for the recording to confirm (#1133): a field the page does not carry is left out,
 * and the server says what it could not read. */
export function leagueForServer(raw: unknown): Json | null {
  if (!isJson(raw)) return null;
  const draft = isJson(raw.draft) ? raw.draft : {};
  return {
    ...pick(raw, ["name", "num_teams", "keeper_count", "max_roster_size"]),
    draft: pick(draft, ["draft_type", "is_auction", "status", "pick_seconds", "draft_time"]),
    roster_positions: list(raw.roster_positions, 40).map((s) => pick(s, ["position", "count"])),
    scoring: list(raw.scoring, 400).map((rule) => ({
      ...pick(rule, ["stat_id", "name", "display_name", "position_type", "value"]),
      bonuses: list(rule.bonuses, 20).map((b) => pick(b, ["target", "points"])),
    })),
    teams: list(raw.teams, 64).map((t) => pick(t, ["team_id", "name", "draft_position"])),
  };
}

/** The players as the server reads them: id, name, positions, team, Yahoo's rank. */
export function playersForServer(raw: unknown): Json[] | null {
  if (!Array.isArray(raw)) return null;
  const out: Json[] = [];
  for (const player of raw) {
    if (!isJson(player) || !Number.isInteger(player.id)) continue;
    out.push(pick(player, ["id", "name", "position", "team", "rank", "adp"]));
    if (out.length >= 6000) break;
  }
  return out;
}
