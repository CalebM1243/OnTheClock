/**
 * The "Use" view of All players (#2080): which columns each position has, which three a
 * phone shows, and what is chosen when the view or the position changes. No browser globals.
 */
import type { PlayerUseOut } from "../core/api.gen";
import type { Choices, ListPosition, UseSort } from "./players-load";

export interface UseColumn {
  readonly sort: UseSort;
  readonly key: keyof PlayerUseOut;
  /** In the heading. */
  readonly label: string;
  /** Said in place of a heading that is shortened. */
  readonly said?: string;
}

const column = (sort: UseSort, key: keyof PlayerUseOut, label: string, said?: string): UseColumn =>
  said === undefined ? { sort, key, label } : { sort, key, label, said };

const SNAPS = column("snaps", "snaps", "Snaps", "Share of snaps");
const TOUCHES = column("touches", "touches", "Touches");
const TARGETS = column("targets", "targets", "Targets");
const CARRIES = column("carries", "carries", "Carries");
const NEAR = column("near_goal", "nearGoal", "In 20", "Chances inside the 20");
const CATCHES = column("catches", "catches", "Catches");
const YARDS = column("yards", "yards", "Yards", "Rushing and receiving yards");
const TOUCHDOWNS = column("touchdowns", "touchdowns", "TD", "Rushing and receiving touchdowns");
const PASSES = column("passes", "passes", "Passes");
const PASS_YARDS = column("pass_yards", "passYards", "Pass yds", "Passing yards");
const PASS_TD = column("pass_touchdowns", "passTouchdowns", "Pass TD", "Passing touchdowns");
const PICKS = column("interceptions", "interceptions", "INT", "Interceptions");

const ALL_USE: ReadonlySet<Choices["sort"]> = new Set(
  [SNAPS, TOUCHES, TARGETS, CARRIES, NEAR, CATCHES, YARDS, TOUCHDOWNS, PASSES, PASS_YARDS]
    .concat([PASS_TD, PICKS])
    .map((one) => one.sort),
);

/** The first three are what a phone shows. */
const ANY = [SNAPS, TOUCHES, YARDS, TOUCHDOWNS];
const RECEIVING = [SNAPS, TARGETS, YARDS, CATCHES, TOUCHDOWNS, NEAR];
const COLUMNS: Partial<Record<ListPosition, readonly UseColumn[]>> = {
  QB: [PASSES, PASS_YARDS, PASS_TD, PICKS, CARRIES, YARDS],
  RB: [SNAPS, CARRIES, TARGETS, YARDS, TOUCHDOWNS, CATCHES, NEAR],
  WR: RECEIVING,
  TE: RECEIVING,
};

export const useColumns = (position: ListPosition | null): readonly UseColumn[] =>
  (position === null ? undefined : COLUMNS[position]) ?? ANY;

/** Kickers and defenses have no use to show. */
export const hasUse = (position: ListPosition | null): boolean =>
  position !== "K" && position !== "DEF";

/** The columns a phone shows: the first three, the sorted one always among them. */
export function onPhone(
  columns: readonly UseColumn[],
  sort: Choices["sort"],
): ReadonlySet<UseSort> {
  const first = columns.slice(0, 3).map((one) => one.sort);
  const sorted = columns.find((one) => one.sort === sort)?.sort;
  const shown =
    sorted === undefined || first.includes(sorted) ? first : [...first.slice(0, 2), sorted];
  return new Set(shown);
}

const POINTS_SORTS: ReadonlySet<Choices["sort"]> = new Set<Choices["sort"]>([
  "points",
  "per_game",
  "ahead",
  "owned",
]);

/** The choices made whole: no "Use" for a kicker or defense, and a sort that the table has
 * a column for. A wide table (`all`) holds every column, so it keeps any sort but a use one
 * that its position doesn't have. */
export function settled(choices: Choices): Choices {
  const show = choices.show === "use" && hasUse(choices.position) ? "use" : "points";
  const { sort, position } = choices;
  if (sort === "name") return { ...choices, show };
  const columns = useColumns(position);
  const used = hasUse(position) && columns.some((one) => one.sort === sort);
  if (choices.all === true) {
    const known = used || !ALL_USE.has(sort);
    return { ...choices, show, sort: known ? sort : "points" };
  }
  if (show === "points") {
    return { ...choices, show, sort: POINTS_SORTS.has(sort) ? sort : "points" };
  }
  if (used) return { ...choices, show };
  // Snaps first would put blockers on top: the second column is what he was given.
  return { ...choices, show, sort: columns[position === "QB" ? 0 : 1]?.sort ?? "touches" };
}
