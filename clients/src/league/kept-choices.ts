/** What a reload keeps of "All players" (issue #2984), and what makes sense of it. */
import { oneOf, record, yesNo, type Check } from "../site/keep-choice";
import type { Choices, ListPosition, ListSort, Over } from "./players-load";

/** Every sort there is; the type makes a new one be listed here. */
const SORTS: Readonly<Record<ListSort, true>> = {
  points: true,
  per_game: true,
  ahead: true,
  name: true,
  games: true,
  last: true,
  owned: true,
  started: true,
  change: true,
  bye: true,
  opponent: true,
  snaps: true,
  touches: true,
  targets: true,
  carries: true,
  near_goal: true,
  catches: true,
  yards: true,
  touchdowns: true,
  passes: true,
  pass_yards: true,
  pass_touchdowns: true,
  interceptions: true,
};

const AT_POSITION = oneOf<ListPosition | null>(null, "QB", "RB", "WR", "TE", "K", "DEF");
const AT_SORT = oneOf(...(Object.keys(SORTS) as ListSort[]));
const AT_OVER = oneOf<Over>("season", "4", "1");
const AT_SHOW = oneOf<Choices["show"]>("points", "use");

export const keptChoices: Check<Choices> = (value) => {
  const kept = record(value);
  if (kept === undefined) return undefined;
  const parts = {
    // `null` is "All", so a missing position must not pass for it.
    position: "position" in kept ? AT_POSITION(kept.position) : undefined,
    freeOnly: yesNo(kept.freeOnly),
    over: AT_OVER(kept.over),
    sort: AT_SORT(kept.sort),
    show: AT_SHOW(kept.show),
  };
  if (Object.values(parts).includes(undefined)) return undefined;
  return {
    ...(parts as Choices),
    picked: kept.picked === true,
    flipped: kept.flipped === true,
    all: kept.all === true,
  };
};
