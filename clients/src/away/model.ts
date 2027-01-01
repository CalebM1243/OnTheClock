/**
 * The list a person types into ESPN or Sleeper when they can't be at their draft (issue
 * #2976): My plan's players by round, then My list in its order, kickers and defenses last.
 * Nothing here ranks or suggests: the order and the players are the person's own.
 */
import type { BoardPlayer, PlanRound } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { listTag } from "../core/my-list";
import { bareId } from "../core/player-id";
import { tagOf, type PlayerTag } from "../core/tags";

export interface Entry {
  readonly id: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  /** Average pick from the board, where My plan shows who lasts by it. */
  readonly adp: number | null;
}

export interface Lines {
  readonly entries: readonly Entry[];
  /** Listed players the board doesn't name, so they can't be shown. */
  readonly unknown: number;
}

/** The bare ids on My list, in the person's order; those without a place follow by the
 * board's own order. */
export function listIds(
  tags: ReadonlyMap<string, PlayerTag>,
  board: readonly BoardPlayer[],
): readonly string[] {
  const rank = new Map(board.map((p) => [bareId(p.playerId), p.valueRank]));
  const ids = new Set<string>();
  for (const id of tags.keys()) if (listTag(tags, id) !== null) ids.add(bareId(id));
  const place = (id: string): number => tagOf(tags, id)?.place ?? Number.MAX_SAFE_INTEGER;
  const value = (id: string): number => rank.get(id) ?? Number.MAX_SAFE_INTEGER;
  return [...ids].sort((a, b) => place(a) - place(b) || value(a) - value(b));
}

const LATE = new Set(["K", "DEF", "DST"]);

export function entries(
  rounds: readonly PlanRound[],
  tags: ReadonlyMap<string, PlayerTag>,
  board: readonly BoardPlayer[],
): Lines {
  const known = new Map(board.map((p) => [bareId(p.playerId), p]));
  const out: Entry[] = [];
  const seen = new Set<string>();
  let unknown = 0;
  const add = (id: string, from: Omit<Entry, "adp" | "id"> | undefined): void => {
    const key = bareId(id);
    if (seen.has(key)) return;
    seen.add(key);
    if (from === undefined) {
      unknown += 1;
      return;
    }
    const { name, position, team } = from;
    out.push({ id: key, name, position, team, adp: known.get(key)?.adp ?? null });
  };
  for (const round of [...rounds].sort((a, b) => a.round - b.round)) {
    for (const player of round.players ?? []) add(player.playerId, player);
  }
  for (const id of listIds(tags, board)) add(id, known.get(id));
  const late = (e: Entry): number => (e.position !== null && LATE.has(e.position) ? 1 : 0);
  return { entries: out.sort((a, b) => late(a) - late(b)), unknown };
}

/** The one position every player My plan names for a round shares, or `null`. */
export function roundPosition(round: PlanRound): string | null {
  const positions = new Set((round.players ?? []).map((p) => p.position));
  const [only] = positions;
  return positions.size === 1 ? (only ?? null) : null;
}

/** A position as ESPN writes it. */
export const espnPosition = (position: string): string =>
  position === "DEF" || position === "DST" ? "D/ST" : position;

/** ESPN stops taking changes this long before its draft. */
export const ESPN_CLOSES_MS = 60 * 60_000;

/** The list as plain text, a line each. */
export function listText(list: readonly Entry[]): string {
  return list
    .map((e, i) => `${i + 1}. ${[e.name, e.position, e.team].filter(Boolean).join(", ")}`)
    .join("\n");
}

export const TICKS_KEY = "ontheclock.away.v1";
const KEEP = 10;

function allTicks(store: TextStore): Record<string, string[]> {
  try {
    const raw: unknown = JSON.parse(store.getItem(TICKS_KEY) ?? "{}");
    if (typeof raw !== "object" || raw === null) return {};
    const good = Object.entries(raw).filter(
      (e): e is [string, string[]] =>
        Array.isArray(e[1]) && e[1].every((id) => typeof id === "string"),
    );
    return Object.fromEntries(good);
  } catch {
    return {};
  }
}

/** What has been ticked for this league's draft of `season`. */
export function loadTicks(store: TextStore, key: string, season: number): ReadonlySet<string> {
  return new Set(allTicks(store)[`${key}:${season}`]);
}

export function saveTicks(
  store: TextStore,
  key: string,
  season: number,
  ticks: ReadonlySet<string>,
): void {
  const at = `${key}:${season}`;
  const others = Object.entries(allTicks(store)).filter(([k]) => k !== at);
  const next = [...others, [at, [...ticks]] as const].slice(-KEEP);
  try {
    store.setItem(TICKS_KEY, JSON.stringify(Object.fromEntries(next)));
  } catch {
    // A full or private store: the ticks last this visit.
  }
}
