/** The players to choose from: Sleeper's public list, read by this browser once a day and
 * kept, so the search works with no connection once the page has been open. */
import type { TextStore } from "../dashboard/remembered";
import type { Player } from "./model";

export const PLAYERS_KEY = "ontheclock.host.players.v1";
export const SLEEPER_PLAYERS = "https://api.sleeper.app/v1/players/nfl";
const DAY_MS = 24 * 60 * 60_000;
const LOAD_MS = 60_000;
const POSITIONS = new Set(["QB", "RB", "WR", "TE", "K", "DEF"]);
/** A player with no team is listed only when Sleeper still ranks him this high. */
const RANKED = 1000;
const UNRANKED = 9_999_999;

export interface Listed extends Player {
  readonly rank: number;
}

export type PlayersFetch = (
  url: string,
  init: { readonly signal: AbortSignal },
) => Promise<{ readonly ok: boolean; json(): Promise<unknown> }>;

type Row = [string, string, string, string | null, number];

/** The drafted positions' players from Sleeper's answer, best known first. */
export function fromSleeper(body: unknown): Listed[] {
  if (typeof body !== "object" || body === null) return [];
  const found: Listed[] = [];
  for (const [id, value] of Object.entries(body as Record<string, Record<string, unknown>>)) {
    const { position, team, search_rank: ranked, active } = value;
    if (active !== true || typeof position !== "string" || !POSITIONS.has(position)) continue;
    const rank = typeof ranked === "number" ? ranked : UNRANKED;
    const club = typeof team === "string" ? team : null;
    const name = [value.first_name, value.last_name].filter((p) => typeof p === "string").join(" ");
    if (name === "" || (club === null && rank >= RANKED)) continue;
    found.push({ id, name, position, team: club, rank });
  }
  return found.sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
}

export function keptPlayers(store: TextStore): { readonly at: number; readonly players: Listed[] } {
  try {
    const kept = JSON.parse(store.getItem(PLAYERS_KEY) ?? "null") as {
      at: number;
      rows: Row[];
    } | null;
    const players = (kept?.rows ?? []).map(([id, name, position, team, rank]) => ({
      id,
      name,
      position,
      team,
      rank,
    }));
    return { at: kept?.at ?? 0, players };
  } catch {
    return { at: 0, players: [] };
  }
}

/** A day-old list, or none, is read again; when that fails the kept one stays. */
export async function loadPlayers(
  fetch: PlayersFetch,
  store: TextStore,
  now: number,
): Promise<Listed[]> {
  const kept = keptPlayers(store);
  if (kept.players.length > 0 && now - kept.at < DAY_MS) return kept.players;
  try {
    const answer = await fetch(SLEEPER_PLAYERS, { signal: AbortSignal.timeout(LOAD_MS) });
    const players = answer.ok ? fromSleeper(await answer.json()) : [];
    if (players.length === 0) return kept.players;
    const rows: Row[] = players.map((p) => [p.id, p.name, p.position, p.team, p.rank]);
    try {
      store.setItem(PLAYERS_KEY, JSON.stringify({ at: now, rows }));
    } catch {
      // Full or blocked: the list serves this visit.
    }
    return players;
  } catch {
    return kept.players;
  }
}

/** Lower case, accents and punctuation gone: "Ja'Marr Chase" is "jamarr chase". */
export const plain = (value: string): string =>
  value
    .normalize("NFD")
    .toLowerCase()
    .replace(/[^a-z0-9 ]/g, "")
    .trim();

/** The players a few typed letters name, best known first; a word's start comes before
 * the middle of one. */
export function search(players: readonly Listed[], typed: string, most = 6): Listed[] {
  const query = plain(typed);
  if (query.length < 2) return [];
  const starts: Listed[] = [];
  const within: Listed[] = [];
  for (const player of players) {
    const name = plain(player.name);
    if (name.startsWith(query) || name.includes(` ${query}`)) starts.push(player);
    else if (name.includes(query)) within.push(player);
    if (starts.length >= most) break;
  }
  return [...starts, ...within].slice(0, most);
}

/** A player the list doesn't have, added by name. */
export const byHand = (name: string, position: string): Player => ({
  id: `own:${plain(name)}`,
  name: name.trim().slice(0, 60),
  position,
  team: null,
});
