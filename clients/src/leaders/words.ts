/** The page's sentences and its `#week-5` addresses. */
import type { LeaderOut, WeekLeadersOut } from "../core/api.gen";
import type { Week } from "./load";

export const SEASON_HASH = "#season";

export function weekFromHash(hash: string): Week {
  if (hash === SEASON_HASH) return 0;
  const found = /^#week-(\d{1,2})$/.exec(hash);
  const week = found === null ? 0 : Number(found[1]);
  return week >= 1 && week <= 18 ? week : null;
}

export const weekHash = (week: number): string => (week === 0 ? SEASON_HASH : `#week-${week}`);

export function heading(leaders: WeekLeadersOut): string {
  const when = leaders.week === 0 ? "Season so far" : `Week ${leaders.week}`;
  return `${leaders.season} · ${when}`;
}

export const points = (value: number): string => value.toFixed(1);

/** "Your best possible was 148.2, the week's was 262.9." */
export function comparison(leaders: WeekLeadersOut): string | null {
  if (leaders.yours === null) return null;
  const was = leaders.soFar ? "is" : "was";
  return `Your best possible ${was} ${points(leaders.yours)}, the week's ${was} ${points(leaders.total)}.`;
}

/** Whose he is in the league; "" without a league. */
export function holder(player: LeaderOut): string {
  if (player.status === "yours") return "Yours";
  if (player.status === "free") return "Free";
  return player.owner ?? "";
}

/** "QB · KC vs DEN"; over a season there is no one opponent. */
export function under(player: LeaderOut): string {
  const club = [player.team, player.opponent].filter(Boolean).join(" vs ");
  return [player.position, club].filter(Boolean).join(" · ");
}

export const NAMES: Readonly<Record<string, string>> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
  K: "Kickers",
  DEF: "Defenses",
};
