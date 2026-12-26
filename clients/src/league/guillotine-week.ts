/**
 * Where a guillotine week stands (#1462), from the numbers each living team's chance was
 * worked out from: whose score there is to beat, by how much, and, once nobody in the
 * league has a player left, who had the lowest. Nothing here is a new estimate, and an
 * answer from an older server (no scores or projections) says none of it.
 */
import type { Guillotine } from "../core/api.gen";
import { ordinal } from "../core/format";
import type { LineupRiskOut, LineupSurviveOut } from "../core/api.gen";

export const SITES = { sleeper: "Sleeper", espn: "ESPN", yahoo: "Yahoo" } as const;
export type Site = keyof typeof SITES;

/** Scores closer than this are the same score. */
const EVEN = 0.005;

/** Whether the server sent where each team stands. */
export function hasStandings(survive: LineupSurviveOut): boolean {
  return (
    survive.teams.length > 0 && survive.teams.every((team) => typeof team.projected === "number")
  );
}

/** Nobody in the league has a player left and every score is known: the week is decided. */
export function isSettled(survive: LineupSurviveOut): boolean {
  return (
    survive.teamsLeft > 1 &&
    survive.teams.length > 0 &&
    survive.teams.every((team) => team.left === 0 && typeof team.points === "number")
  );
}

/** Two teams in the league's last week: whoever stays wins it. */
export function decidesLeague(survive: LineupSurviveOut): boolean {
  return survive.lastWeek && survive.teamsLeft === 2;
}

/** What the chance is a chance of, after "to". */
export function aimWords(survive: LineupSurviveOut): string {
  return decidesLeague(survive) ? "win the league" : "survive this week";
}

const mineOf = (survive: LineupSurviveOut): LineupRiskOut | undefined =>
  survive.teams.find((team) => team.mine);

/** The other team lowest by `of`. */
function lowestOther(
  survive: LineupSurviveOut,
  of: (team: LineupRiskOut) => number,
): LineupRiskOut | undefined {
  const others = survive.teams.filter((team) => !team.mine);
  return others.sort((a, b) => of(a) - of(b))[0];
}

/** How a settled week went for me; null while it is still open. */
export function outcomeOf(survive: LineupSurviveOut): "through" | "lowest" | "tied" | null {
  const mine = mineOf(survive);
  const other = lowestOther(survive, (team) => team.points ?? 0);
  if (!isSettled(survive) || mine === undefined || other === undefined) return null;
  const margin = (mine.points ?? 0) - (other.points ?? 0);
  if (Math.abs(margin) < EVEN) return "tied";
  return margin > 0 ? "through" : "lowest";
}

/** The gap to the team projected lowest, once games are on. */
function gapLine(survive: LineupSurviveOut): string | null {
  // A team whose score didn't come counts as 0, so the lowest can't be told.
  if (survive.teams.some((team) => typeof team.points !== "number")) return null;
  const mine = mineOf(survive);
  const other = lowestOther(survive, (team) => team.projected);
  if (mine === undefined || other === undefined) return null;
  const gap = mine.projected - other.projected;
  if (Math.abs(gap) < 0.05) return `Projected level with the lowest, ${other.team}.`;
  return gap > 0
    ? `Projected ${gap.toFixed(1)} above the lowest, ${other.team}.`
    : `Projected lowest, ${(-gap).toFixed(1)} behind ${other.team}.`;
}

/** The line under the matchup: who there is to beat, or how the week ended. */
export function standingLine(survive: LineupSurviveOut, site: Site | undefined): string | null {
  if (survive.teamsLeft < 2 || !hasStandings(survive)) return null;
  const name = site === undefined ? "Your league's site" : SITES[site];
  const outcome = outcomeOf(survive);
  if (outcome === "tied") return `Tied for the lowest score. ${name} decides who is out.`;
  if (outcome === "lowest") {
    return `You had the lowest score. ${name} makes it official on Tuesday.`;
  }
  if (outcome === "through") {
    const last = lowestOther(survive, (team) => team.points ?? 0)?.team ?? "";
    return decidesLeague(survive)
      ? `You won the league. ${last} had the lower score.`
      : `You're through. ${last} had the lowest score.`;
  }
  // Before the first score there is nothing to be ahead of.
  if (survive.teams.every((team) => typeof team.points !== "number")) {
    return `The lowest of ${survive.teamsLeft} scores is out.`;
  }
  return gapLine(survive);
}

/** My team is out and the league is still being played. A finished league has its own page. */
export const outOf = (league: Guillotine | null | undefined): Guillotine | null =>
  league?.youAreOut === true && !league.over ? league : null;

/** "6th of 17 teams": the place is the teams still in when you went out, counted from weeks.
 * Teams out in one week share it. `null` when any team's week isn't known. */
export function placeText(league: Guillotine): string | null {
  const week = league.outWeek;
  // A kept answer from before the server sent this has no list.
  const out = (league as { readonly out?: Guillotine["out"] }).out;
  // One team out in a week nobody knows could stand above or below you.
  if (week === null || out === undefined || out.some((team) => team.week === null)) return null;
  const later = out.filter((team) => (team.week ?? 0) > week).length;
  const place = league.teams.length + later + 1;
  const tied = out.some((team) => !team.mine && team.week === week);
  const words = `${ordinal(place)} of ${league.teams.length + out.length} teams`;
  return tied ? `Tied for ${words}` : words;
}

export const teamsLeftText = (n: number): string => (n === 1 ? "1 team left" : `${n} teams left`);
