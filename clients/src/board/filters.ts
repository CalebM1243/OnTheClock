/** The Board's filters (issue #2116): which players pass, how many are on, and what to say.
 * Plain functions; the filter is kept for the tab, so that a reload doesn't lose it. */
import type { BoardPlayer } from "../core/api.gen";
import { oneOf, record, shortText, yesNo } from "../site/keep-choice";
import { changeText, TAGS, type Tag } from "./model";

export type TagChoice = Tag | "none";
export type Hurt = "any" | "hide" | "only";

export interface Filters {
  readonly rookies: boolean;
  /** A club's letters; empty: every club. */
  readonly club: string;
  /** Any of these tags passes; none chosen: every player. */
  readonly tags: readonly TagChoice[];
  readonly hurt: Hurt;
  /** Average pick moved up, or down; both: moved either way. */
  readonly up: boolean;
  readonly down: boolean;
}

export const NO_FILTERS: Filters = {
  rookies: false,
  club: "",
  tags: [],
  hurt: "any",
  up: false,
  down: false,
};

const AT_TAG = oneOf<TagChoice>(...TAGS, "none");
const AT_HURT = oneOf<Hurt>("any", "hide", "only");

/** A filter as it was kept; `undefined` when any part of it makes no sense. */
export function keptFilters(value: unknown): Filters | undefined {
  const kept = record(value);
  if (kept === undefined || !Array.isArray(kept.tags)) return undefined;
  const tags = kept.tags.map(AT_TAG);
  const parts = {
    rookies: yesNo(kept.rookies),
    club: shortText(kept.club),
    hurt: AT_HURT(kept.hurt),
    up: yesNo(kept.up),
    down: yesNo(kept.down),
  };
  if ([...tags, ...Object.values(parts)].includes(undefined)) return undefined;
  return { ...parts, tags } as Filters;
}

/** How many of the sheet's questions have an answer. */
export function countOn(filters: Filters): number {
  const { rookies, club, tags, hurt, up, down } = filters;
  return [rookies, club !== "", tags.length > 0, hurt !== "any", up, down].filter(Boolean).length;
}

export interface FilterFrom {
  readonly tagOf: (playerId: string) => Tag | null;
  /** The span the average picks moved over; null while there is none. */
  readonly days: number | null;
}

function moved(player: BoardPlayer, filters: Filters, days: number | null): boolean {
  if (!filters.up && !filters.down) return true;
  if (changeText(player, days) === "") return false;
  return (player.adpChange ?? 0) > 0 ? filters.up : filters.down;
}

function hurtPasses(player: BoardPlayer, hurt: Hurt): boolean {
  if (hurt === "any") return true;
  return (player.injury !== null) === (hurt === "only");
}

export function filtered(
  players: readonly BoardPlayer[],
  filters: Filters,
  from: FilterFrom,
): readonly BoardPlayer[] {
  if (countOn(filters) === 0) return players;
  const { rookies, club, tags } = filters;
  return players.filter(
    (p) =>
      (!rookies || p.rookie === true) &&
      (club === "" || p.team === club) &&
      (tags.length === 0 || tags.includes(from.tagOf(p.playerId) ?? "none")) &&
      hurtPasses(p, filters.hurt) &&
      moved(p, filters, from.days),
  );
}

/** "14 rookies." or "1 player.", for the line over the list. */
export function foundWords(count: number, filters: Filters): string {
  const noun = filters.rookies ? "rookie" : "player";
  return `${count} ${noun}${count === 1 ? "" : "s"}.`;
}

/** The clubs the list has players of, in order. */
export function clubsOf(players: readonly BoardPlayer[]): readonly string[] {
  return [...new Set(players.flatMap((p) => (p.team === null ? [] : [p.team])))].sort();
}
