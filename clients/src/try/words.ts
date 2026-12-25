/** The words the try-draft page says, from a pack's numbers. */
import { pickLabel, percent } from "../core/format";
import { reasonsFor } from "../core/view";
import type { Option } from "../core/api.gen";
import { TEAMS, TURNS, type Board, type Choice, type Ending, type Passed, type Seen } from "./data";

/** A choice as the live panel's option. What a pack leaves out (projected points and
 * the like) gets a stand-in the reasons never say. */
function option(choice: Choice): Option {
  return {
    ...choice,
    findings: [],
    pHere: 1,
    pTop: null,
    points: 0,
    score: 0,
    teamValue: 0,
    value: null,
  };
}

/** The pick the person is on at `turn` (0 first), in a 12-team snake from spot 6. */
export function turnPick(turn: number): number {
  return turn % 2 === 0 ? turn * TEAMS + 6 : turn * TEAMS + 7;
}

/** Why ours is first: the live panel's own reasons. */
export function whyOurs(board: Board): string[] {
  const [best, next] = board.choices.map(option);
  if (best === undefined) return [];
  return reasonsFor(
    best,
    next,
    true,
    pickLabel(turnPick(board.team.length + 1), TEAMS),
    null,
    board.openSlots,
    board.orderedBy === "planner",
    { rest: board.choices.slice(1).map(option) },
  );
}

export function behindWords(behind: number | null): string {
  if (behind === null) return "Next on other drafters' lists";
  const points = Math.round(behind);
  return points < 1 ? "Level with our pick" : `${points} behind our pick`;
}

/** "Since your last pick: A, B, C and 9 more went." */
export function sinceWords(since: readonly Seen[], first: boolean): string {
  if (since.length === 0) return "";
  const lead = first ? "Before you" : "Since your last pick";
  const names = since.map((p) => p.name);
  if (names.length === 1) return `${lead}: ${names[0]} went.`;
  const shown = names.length > 4 ? names.slice(0, 3) : names.slice(0, -1);
  const last = names.length > 4 ? `${names.length - 3} more` : names[names.length - 1];
  return `${lead}: ${shown.join(", ")} and ${last} went.`;
}

const GRADES = ["F", "D-", "D", "D+", "C-", "C", "C+", "B-", "B", "B+", "A-", "A", "A+"];

/** The playoff chance as shown, in whole percent (the win rate when there is none). */
function shownChance(ending: Ending): number {
  return Math.round((ending.result.playoffs ?? ending.result.winRate) * 100);
}

/** What to say when theirs is as good as ours or better: "" when it is not. */
export function verdict(theirs: Ending, ours: Ending): string {
  const grade = GRADES.indexOf(theirs.result.grade) - GRADES.indexOf(ours.result.grade);
  const ahead = grade !== 0 ? grade : shownChance(theirs) - shownChance(ours);
  if (ahead > 0) return "You beat our picks";
  return ahead === 0 ? "You matched our picks" : "";
}

export function chanceWords(ending: Ending): string {
  const { playoffs, winRate } = ending.result;
  return playoffs === null
    ? `${percent(winRate)} of games won`
    : `${percent(playoffs)} to make the playoffs`;
}

export interface Guess {
  readonly passed: Passed;
  /** The turn's own pick, to count how long he lasted from. */
  readonly at: number;
}

export interface Guesses {
  /** The three with the highest chance, whatever happened to them. */
  readonly top: readonly Guess[];
  readonly rest: readonly Guess[];
  readonly summary: string;
}

export function guesses(ending: Ending): Guesses {
  const each = ending.passed.length / TURNS;
  const all = ending.passed.map((passed, i) => ({ passed, at: turnPick(Math.floor(i / each)) }));
  const ranked = [...all].sort((a, b) => (b.passed.chance ?? -1) - (a.passed.chance ?? -1));
  const expected = Math.round(all.reduce((sum, g) => sum + (g.passed.chance ?? 0), 0));
  const held = all.filter((g) => g.passed.takenAt === null).length;
  const did = held === 0 ? "None did." : `${held} did.`;
  return {
    top: ranked.slice(0, 3),
    rest: ranked.slice(3),
    summary: `You passed on ${all.length} players. We expected about ${expected} to last to your next pick. ${did}`,
  };
}

export function fateWords(guess: Guess): string {
  const { takenAt } = guess.passed;
  if (takenAt === null) return "still there";
  const later = takenAt - guess.at;
  return `gone ${later} ${later === 1 ? "pick" : "picks"} later`;
}

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

/** "Player numbers from 22 August"; "" without a date. */
export function numbersWords(date: string | null): string {
  const found = /^\d{4}-(\d{2})-(\d{2})$/.exec(date ?? "");
  const month = found === null ? undefined : MONTHS[Number(found[1]) - 1];
  return month === undefined ? "" : `Player numbers from ${Number(found?.[2])} ${month}.`;
}
