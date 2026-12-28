/** How teams were built, in words (issue #2206). It says what happened, not who managed well. */
import type { BuiltOut, BuiltViewOut, TeamBuiltOut } from "../core/api.gen";
import { teamLabel } from "./names";

export const SOURCES = ["drafted", "kept", "added", "traded", "before", "other"] as const;
export type Source = (typeof SOURCES)[number];

export const LABEL: Readonly<Record<Source, string>> = {
  drafted: "Drafted",
  kept: "Kept",
  added: "Picked up",
  traded: "Traded for",
  before: "On the team before this season",
  other: "Other",
};

export interface Share {
  readonly source: Source;
  readonly points: number;
  /** Whole percents; the shares of one team add to 100. */
  readonly percent: number;
}

/** A team's sources with their share of its points; the largest remainders round up. */
export function shares(points: BuiltViewOut["points"]): readonly Share[] {
  const found = SOURCES.flatMap((source) => {
    const value = points[source];
    return value === undefined || value <= 0 ? [] : [{ source, points: value }];
  });
  const total = found.reduce((sum, s) => sum + s.points, 0);
  const exact = found.map((s) => (100 * s.points) / total);
  const percents = exact.map(Math.floor);
  const left = 100 - percents.reduce((sum, p) => sum + p, 0);
  const byRemainder = exact
    .map((value, i) => ({ i, rest: value - Math.floor(value) }))
    .sort((a, b) => b.rest - a.rest);
  for (const { i } of byRemainder.slice(0, found.length === 0 ? 0 : left)) {
    percents[i] = (percents[i] ?? 0) + 1;
  }
  return found.map((s, i) => ({ ...s, percent: percents[i] ?? 0 }));
}

/** "Drafted 58%, picked up 31%, traded for 11%". */
export function mixWords(list: readonly Share[]): string {
  const words = list.map(({ source, percent }) => `${LABEL[source].toLowerCase()} ${percent}%`);
  const said = words.join(", ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

export function teamName(built: BuiltOut, team: number): string {
  const name = teamLabel(built.teamNames, team);
  return team === built.myTeam ? `${name} (you)` : name;
}

export const viewOf = (team: TeamBuiltOut, skill: boolean): BuiltViewOut =>
  skill ? team.skill : team.all;

const WHAT: Readonly<Partial<Record<Source, string>>> = {
  added: "pickups",
  traded: "trades",
  drafted: "draft",
};

/** The team with the most points of a source (the first of equals). */
function leader(built: BuiltOut, source: Source, skill: boolean): TeamBuiltOut | undefined {
  const of = (team: TeamBuiltOut): number => viewOf(team, skill).points[source] ?? 0;
  let best: TeamBuiltOut | undefined;
  for (const team of built.teams) {
    if (of(team) > (best === undefined ? 0 : of(best))) best = team;
  }
  return best;
}

const FROM: Readonly<Record<Source, string>> = {
  drafted: "your draft",
  kept: "your keepers",
  added: "your pickups",
  traded: "your trades",
  before: "players already on your team",
  other: "other moves",
};

/** "Your pickups gave more than anyone's", or the league's leader when nobody is "you". */
function leading(built: BuiltOut): string | null {
  const mine = built.teams.find((t) => t.team === built.myTeam);
  for (const source of ["added", "traded", "drafted"] as const) {
    const top = leader(built, source, true);
    if (top === undefined || (mine !== undefined && top !== mine)) continue;
    const points = Math.round(top.skill.points[source] ?? 0);
    const whose = mine === undefined ? `${teamName(built, top.team)}'s` : "your";
    return `${whose} ${WHAT[source] ?? ""} gave more than anyone's: ${points} points.`;
  }
  return null;
}

/** One sentence worth knowing, without kickers and defenses (their streams make pickups
 * look large), and saying so: the bar under it may count them. */
export function finding(built: BuiltOut): string {
  const start = "Without kickers and defenses, ";
  const first = leading(built);
  if (first !== null) return start + first;
  const mine = built.teams.find((t) => t.team === built.myTeam);
  const [largest] = [...shares(mine?.skill.points ?? {})].sort((a, b) => b.points - a.points);
  if (largest === undefined) return "No starting points are counted yet.";
  return `${start}${largest.percent}% of your points came from ${FROM[largest.source]}.`;
}
