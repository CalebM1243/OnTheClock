/**
 * Geometry and wording for the playoff-odds chart: pure functions, so the picture can
 * be tested without a browser.
 */
import type {
  BracketOut,
  BracketTeamOut,
  OddsSwingOut,
  OddsTeamOut,
  PlayoffOdds,
} from "../core/api.gen";
import { spreadLabels } from "./chartkit";
import { teamLabel, teamLabelFor } from "./names";
import { plural } from "./plural";

export const CHART = { width: 720, height: 320, left: 44, right: 36, top: 16, bottom: 32 } as const;

export type Metric = "playoffs" | "title";

/** x of the i-th of n weeks, in a chart `width` wide. One week sits in the middle. */
export function xAt(index: number, count: number, width: number = CHART.width): number {
  const span = width - CHART.left - CHART.right;
  return count <= 1 ? CHART.left + span / 2 : CHART.left + (span * index) / (count - 1);
}

/** y of a chance between 0 and 1 (1 at the top). */
export function yAt(chance: number): number {
  const span = CHART.height - CHART.top - CHART.bottom;
  return CHART.top + span * (1 - Math.min(1, Math.max(0, chance)));
}

export function pathOf(values: readonly number[], width: number = CHART.width): string {
  return values
    .map(
      (v, i) =>
        `${i === 0 ? "M" : "L"}${xAt(i, values.length, width).toFixed(1)},${yAt(v).toFixed(1)}`,
    )
    .join(" ");
}

export function percent(chance: number, settled = false): string {
  const value = chance * 100;
  // The odds are simulated: 0 or 1 is not proof, unless every game is played.
  if (!settled && value < 1) return "<1%";
  if (!settled && value > 99) return ">99%";
  if (value > 0 && value < 1) return "<1%";
  if (value > 99 && value < 100) return ">99%";
  return `${Math.round(value)}%`;
}

export function curveOf(team: OddsTeamOut, metric: Metric): readonly number[] {
  return metric === "title" ? team.title : team.playoffs;
}

/** "Little Lambs: playoff odds up 38 points in week 7 (24% to 62%)". */
export function swingText(odds: PlayoffOdds, swing: OddsSwingOut): string {
  const team = odds.teams.find((t) => t.team === swing.team);
  const at = odds.weeks.indexOf(swing.week);
  const after = team?.playoffs[at];
  const before = team?.playoffs[at - 1];
  const points = Math.round(Math.abs(swing.change) * 100);
  const range =
    before === undefined || after === undefined
      ? ""
      : ` (${percent(before)} to ${percent(after, !odds.inSeason && at === odds.weeks.length - 1)})`;
  return `${teamLabelFor(odds.teamNames, swing.team, odds.mine)}: playoff odds ${swing.change >= 0 ? "up" : "down"} ${points} points in week ${swing.week}${range}`;
}

/** The labels' heights when there is no room for all of them: `first`'s, then each one, from
 * the best chance down, that touches none already placed. The rest go unnamed. */
function someRows(
  rows: readonly { readonly team: number; readonly y: number }[],
  gap: number,
  first: readonly number[],
): ReadonlyMap<number, number> {
  const kept = new Map<number, number>();
  const order = [...rows].sort(
    (a, b) => Number(first.includes(b.team)) - Number(first.includes(a.team)),
  );
  for (const { team, y } of order)
    if ([...kept.values()].every((taken) => Math.abs(taken - y) >= gap)) kept.set(team, y);
  return kept;
}

/** A line's label at its right end; teams whose labels would touch are nudged apart. A league
 * with more teams than the chart has room for names `first` (yours, the picked one) and those
 * that fit. */
export function labelRows(
  teams: readonly OddsTeamOut[],
  metric: Metric,
  gap = 13,
  first: readonly number[] = [],
): ReadonlyMap<number, number> {
  const rows = teams
    .map((t) => ({ team: t.team, y: yAt(curveOf(t, metric).at(-1) ?? 0) }))
    .sort((a, b) => a.y - b.y || a.team - b.team);
  const bottom = CHART.height - CHART.bottom;
  if ((rows.length - 1) * gap > bottom - CHART.top) return someRows(rows, gap, first);
  return spreadLabels(rows, gap, bottom);
}

/** The summary a screen reader gets for the whole chart. */
export function chartSummary(odds: PlayoffOdds, metric: Metric): string {
  const last = odds.teams
    .map((t) => ({ team: t.team, value: curveOf(t, metric).at(-1) ?? 0 }))
    .sort((a, b) => b.value - a.value);
  const lead = last[0];
  const what = metric === "title" ? "title" : "playoff";
  return (
    `Line chart of each team's ${what} chances after each of ${plural(odds.weeks.length, "week")}.` +
    (lead ? ` Highest now: ${teamLabel(odds.teamNames, lead.team)} at ${percent(lead.value)}.` : "")
  );
}

/** What the page says about one team's chance right now. */
export interface OwnChance {
  /** Whose chance: yours, or the team picked with the buttons. */
  readonly team: number;
  readonly isMine: boolean;
  /** The big text: "29%", "under 1%", "over 99%", "Made it" or "Missed". */
  readonly big: string;
  /** What the big text is about, with the week it is after. */
  readonly about: string;
  /** The small line under it: the move since last week, the cut-off, the other chance. */
  readonly detail: string;
  /** The same sentence for a screen reader, whole. */
  readonly spoken: string;
  /** `detail` as parts to lay out, before the bracket: how it moved, then the facts. */
  readonly parts?: ChanceParts;
}

export interface ChanceParts {
  readonly move: { readonly text: string; readonly way: "up" | "down" | "same" } | null;
  readonly facts: readonly { readonly figure: string; readonly word: string }[];
}

/**
 * A chance in words. The odds are simulated, so 0 or 1 after rounding is not proof the
 * thing is settled: those read "under 1%" and "over 99%". Only a finished regular
 * season (every game played, so the answer is exactly 0 or 1) says "missed" or "made it".
 */
export function chanceWords(chance: number, settled: boolean): string {
  if (settled && chance <= 0) return "Missed";
  if (settled && chance >= 1) return "Made it";
  const text = percent(chance);
  return text === "<1%" ? "under 1%" : text === ">99%" ? "over 99%" : text;
}

function moveText(now: number, before: number | undefined): string {
  if (before === undefined) return "";
  const a = Math.round(now * 100);
  const b = Math.round(before * 100);
  const was = chanceWords(before, false);
  if (a === b) return `Same as last week (${was}).`;
  if (was === chanceWords(now, false)) return `Same as last week (${was}).`;
  return `${a > b ? "Up" : "Down"} from ${was} last week.`;
}

/** Whose chance the page is about: yours when the answer knows it, else the picked team. */
export function subjectOf(odds: PlayoffOdds, picked: number | null): number | null {
  const known = (n: number | null): n is number =>
    n !== null && odds.teams.some((t) => t.team === n);
  if (known(odds.mine)) return odds.mine;
  return known(picked) ? picked : null;
}

/** The small line: the move since last week, the cut-off, and the other chance. */
function detailOf(odds: PlayoffOdds, row: OddsTeamOut, metric: Metric, settled: boolean): string {
  const curve = curveOf(row, metric);
  const now = curve.at(-1) ?? 0;
  const parts: string[] = [];
  if (!settled) parts.push(moveText(now, curve.at(-2)));
  if (metric === "playoffs") {
    parts.push(`${odds.playoffTeams} of ${odds.teams.length} make it.`);
    const title = row.title.at(-1);
    if (title !== undefined && !(settled && now <= 0)) {
      parts.push(`Title: ${chanceWords(title, false)}.`);
    }
  } else {
    const made = row.playoffs.at(-1);
    if (made !== undefined) parts.push(`Playoffs: ${chanceWords(made, false)}.`);
  }
  return parts.filter((p) => p !== "").join(" ");
}

/** What `detailOf` says, as a move and small facts. */
function partsOf(
  odds: PlayoffOdds,
  row: OddsTeamOut,
  metric: Metric,
  settled: boolean,
): ChanceParts {
  const curve = curveOf(row, metric);
  const now = curve.at(-1) ?? 0;
  const text = settled ? "" : moveText(now, curve.at(-2)).replace(/\.$/, "");
  const way = text.startsWith("Up") ? "up" : text.startsWith("Down") ? "down" : "same";
  const other = metric === "playoffs" ? row.title.at(-1) : row.playoffs.at(-1);
  const out = settled && now <= 0;
  const facts = [
    ...(other === undefined || out
      ? []
      : [
          {
            figure: percent(other),
            word: metric === "playoffs" ? "title chance" : "playoff chance",
          },
        ]),
    ...(metric === "playoffs"
      ? [{ figure: `${odds.playoffTeams} of ${odds.teams.length}`, word: "make the playoffs" }]
      : []),
  ];
  return { move: text === "" ? null : { text, way }, facts };
}

/** How a round reads in a sentence: "the semifinals", "the final", "round 2". */
export function roundText(round: string): string {
  return round.startsWith("round ") ? round : `the ${round}`;
}

/** "an" before a number said with a vowel: eight, eleven, eighteen, eighty-something. */
function articleFor(figure: string): "a" | "an" {
  return /^(8|8\d|11|18)%$/.test(figure) ? "an" : "a";
}

function projectedLine(
  bracket: BracketOut,
  own: BracketTeamOut,
  odds: PlayoffOdds,
  isMine: boolean,
): string {
  const when = bracket.twoWeek ? "over the two weeks" : "this week";
  const who = isMine ? "You're" : `${teamLabelFor(odds.teamNames, own.team, odds.mine)} is`;
  if (own.opponent === null && own.winThis !== null) return `${who} on a bye ${when}.`;
  const other = bracket.teams.find((t) => t.team === own.opponent);
  if (own.projected === null || other === undefined || other.projected === null) return "";
  if (own.winThis === null) return "";
  const chance = chanceWords(own.winThis, false)
    .replace("under 1%", "<1%")
    .replace("over 99%", ">99%");
  return (
    `${who} projected ${Math.round(own.projected)} to ${Math.round(other.projected)} ${when}, ` +
    `${articleFor(chance)} ${chance} chance.`
  );
}

/** The gaps in the set lineups that move this chance: the team's own and this round's
 * opponent's, and what every gap filled would make of it. */
function gapsLine(
  bracket: BracketOut,
  own: BracketTeamOut,
  ownName: string,
  nameOf: (team: number) => string,
): string {
  const other = bracket.teams.find((t) => t.team === own.opponent);
  const parts: string[] = [];
  if (own.holes.length > 0) parts.push(`${ownName} lineup has gaps: ${own.holes.join("; ")}.`);
  if (other !== undefined && other.holes.length > 0) {
    parts.push(`${nameOf(other.team)}'s lineup has gaps: ${other.holes.join("; ")}.`);
  }
  if (parts.length > 0 && own.titleIfFilled !== null) {
    parts.push(`If every gap is filled: ${chanceWords(own.titleIfFilled, false)}.`);
  }
  return parts.join(" ");
}

/** Once the playoffs have started: the chance to win the title from where the bracket stands. */
function bracketChance(
  odds: PlayoffOdds,
  bracket: BracketOut,
  picked: number | null,
): OwnChance | null {
  const team = subjectOf(odds, picked);
  const row = bracket.teams.find((t) => t.team === team);
  if (team === null || row === undefined) return null;
  const isMine = team === odds.mine;
  const name = isMine ? "" : `${teamLabelFor(odds.teamNames, team, odds.mine)}: `;
  const subject = isMine ? "Your chance" : "Chance";
  const who = isMine ? "You" : teamLabelFor(odds.teamNames, team, odds.mine);
  if (row.state === "champion") {
    const text = `${who} won the title`;
    return {
      team,
      isMine,
      big: "Champion",
      about: `${name}${text}`,
      detail: "",
      spoken: `${text}.`,
    };
  }
  if (row.state === "out") {
    const when =
      row.outRound === null ? "Missed the playoffs" : `Out in ${roundText(row.outRound)}`;
    return {
      team,
      isMine,
      big: "Out",
      about: `${name}${when}`,
      detail: "",
      spoken: `${who}: ${when}.`,
    };
  }
  const big = chanceWords(row.title, false);
  const about = `${name}to win the title, from ${roundText(bracket.round)}`;
  const basis = bracket.basis === "points" ? "From points so far. " : "";
  const nameOf = (t: number): string => teamLabelFor(odds.teamNames, t, odds.mine);
  const owner = isMine ? "Your" : `${nameOf(team)}'s`;
  const gaps = gapsLine(bracket, row, owner, nameOf);
  const detail = `${basis}${projectedLine(bracket, row, odds, isMine)} ${gaps}`
    .replace(/\s+/g, " ")
    .trim();
  return { team, isMine, big, about, detail, spoken: `${subject} ${about}: ${big}. ${detail}` };
}

/** What the big number is about, with the week it is after. */
function aboutOf(
  odds: PlayoffOdds,
  metric: Metric,
  name: string,
  week: number,
  settled: boolean,
): string {
  const what = settled
    ? "the playoffs"
    : metric === "title"
      ? "to win the title"
      : "to make the playoffs";
  // After the regular season the answer holds no playoff results: say the number is from before.
  const stale = !odds.inSeason && !settled ? ", before the playoffs started" : "";
  return `${name}${what}, after week ${week}${stale}`;
}

/**
 * Your own chance now (or the picked team's, when yours isn't known), for the chart
 * showing `metric`. `null` when no team is known: the page then asks to pick one.
 */
export function ownChance(
  odds: PlayoffOdds,
  metric: Metric,
  picked: number | null,
): OwnChance | null {
  if (odds.bracket) return bracketChance(odds, odds.bracket, picked);
  const team = subjectOf(odds, picked);
  const row = odds.teams.find((t) => t.team === team);
  const now = row ? curveOf(row, metric).at(-1) : undefined;
  const week = odds.weeks.at(-1);
  if (team === null || row === undefined || now === undefined || week === undefined) return null;
  const isMine = team === odds.mine;
  const big = chanceWords(now, !odds.inSeason && metric === "playoffs");
  const settled = big === "Made it" || big === "Missed";
  const name = isMine ? "" : `${teamLabelFor(odds.teamNames, team, odds.mine)}: `;
  const about = aboutOf(odds, metric, name, week, settled);
  const detail = detailOf(odds, row, metric, settled);
  const subject = isMine ? "Your chance" : "Chance";
  const spoken = settled
    ? `${subject}: ${big === "Made it" ? "made the playoffs" : "missed the playoffs"}. ${detail}`
    : `${subject} ${about}: ${big}. ${detail}`;
  const parts = partsOf(odds, row, metric, settled);
  return { team, isMine, big, about, detail, spoken, parts };
}

/** What a bracket's caveats mean. */
export const CAVEATS: Readonly<Record<string, string>> = {
  "rebuilt from the seeds":
    "The league's own bracket wasn't read, so this one is rebuilt from the seeds and the weeks played.",
  "ESPN brackets are untested":
    "ESPN playoff brackets have not been tested on a real league yet: check the pairings.",
};
