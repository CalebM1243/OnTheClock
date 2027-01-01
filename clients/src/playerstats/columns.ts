/** The table's columns, and the sorting, filtering and spreadsheet made from them. Pure. */
import type { MoreOut, StatRowOut } from "../core/api.gen";
import type { Position } from "./load";

export type Key =
  | "name"
  | "games"
  | "points"
  | "completions"
  | "attempts"
  | "passYards"
  | "passTouchdowns"
  | "interceptions"
  | "carries"
  | "rushYards"
  | "rushTouchdowns"
  | "targets"
  | "catches"
  | "recYards"
  | "recTouchdowns"
  | "snaps"
  | "nearGoal"
  | Exclude<keyof MoreOut, "few">;

export type Dir = "up" | "down";

export interface Column {
  readonly key: Exclude<Key, "name">;
  /** On the head, under its group. */
  readonly short: string;
  /** What it is, in words. */
  readonly said: string;
  /** Said under the "More" table while it is sorted by this. */
  readonly explain?: string;
  /** "3.1 more {noun} than usual", where `said` doesn't read that way. */
  readonly noun?: string;
  /** A rate of these tries: gray, last and off the chart when they are too few. */
  readonly tries?: "targets" | "carries" | "passes";
  /** How it is written, where it isn't a plain count. */
  readonly as?: "one" | "percent";
}

export interface Group {
  readonly label: string;
  readonly columns: readonly Column[];
}

const FIRST: Group = {
  label: "",
  columns: [
    { key: "games", short: "G", said: "Games" },
    { key: "points", short: "Pts", said: "Points" },
  ],
};
const PASSING: Group = {
  label: "Passing",
  columns: [
    { key: "completions", short: "Cmp", said: "Completions" },
    { key: "attempts", short: "Att", said: "Passes thrown" },
    { key: "passYards", short: "Yds", said: "Passing yards" },
    { key: "passTouchdowns", short: "TD", said: "Passing touchdowns" },
    { key: "interceptions", short: "Int", said: "Interceptions" },
  ],
};
const RUSHING: Group = {
  label: "Rushing",
  columns: [
    { key: "carries", short: "Car", said: "Carries" },
    { key: "rushYards", short: "Yds", said: "Rushing yards" },
    { key: "rushTouchdowns", short: "TD", said: "Rushing touchdowns" },
  ],
};
const RECEIVING: Group = {
  label: "Receiving",
  columns: [
    { key: "targets", short: "Tgt", said: "Targets" },
    { key: "catches", short: "Rec", said: "Catches" },
    { key: "recYards", short: "Yds", said: "Receiving yards" },
    { key: "recTouchdowns", short: "TD", said: "Receiving touchdowns" },
  ],
};
const USE: Group = {
  label: "Use",
  columns: [
    { key: "snaps", short: "Snap %", said: "Share of snaps" },
    { key: "nearGoal", short: "Goal", said: "Touches near the goal line" },
  ],
};

const basic = (key: Column["key"], explain: string): Column => ({
  ...([PASSING, RUSHING, RECEIVING, USE]
    .flatMap((group) => group.columns)
    .find((column) => column.key === key) as Column),
  explain,
});

const TARGET_SHARE: Column = {
  key: "targetShare",
  short: "Tgt %",
  said: "Share of team's throws",
  noun: "points of throw share",
  explain: "His part of his team's throws, in the games he played for them.",
  as: "percent",
};
const CARRY_SHARE: Column = {
  key: "carryShare",
  short: "Car %",
  said: "Share of team's carries",
  noun: "points of carry share",
  explain: "His part of his team's carries, in the games he played for them.",
  as: "percent",
};
const CATCH_FIRSTS: Column = {
  key: "recFirstDowns",
  short: "1st",
  said: "Receiving first downs",
  explain: "Catches that gave a first down or a touchdown.",
};
const RUSH_FIRSTS: Column = {
  key: "rushFirstDowns",
  short: "1st",
  said: "Rushing first downs",
  explain: "Carries that gave a first down or a touchdown.",
};

const MORE_CATCHING: Group = {
  label: "Receiving",
  columns: [
    basic("targets", "Throws to him."),
    TARGET_SHARE,
    {
      key: "catchDepth",
      short: "Depth",
      said: "Depth of a catch",
      noun: "yards of catch depth",
      explain: "How far past the line he was when he caught the ball, on average.",
      tries: "targets",
      as: "one",
    },
    {
      key: "yacCatch",
      short: "After",
      said: "Yards after each catch",
      explain: "How far he ran after catching the ball, on average.",
      tries: "targets",
      as: "one",
    },
    CATCH_FIRSTS,
    {
      key: "drops",
      short: "Drop",
      said: "Drops",
      explain: "Throws he should have caught and didn't.",
    },
    {
      key: "yardsTarget",
      short: "Y/Tgt",
      said: "Yards a target",
      explain: "Receiving yards for each throw to him.",
      tries: "targets",
      as: "one",
    },
  ],
};
const MORE_RUSHING: Group = {
  label: "Rushing",
  columns: [
    basic("carries", "Times he ran with the ball."),
    {
      key: "yardsCarry",
      short: "Y/Car",
      said: "Yards a carry",
      explain: "Rushing yards for each carry.",
      tries: "carries",
      as: "one",
    },
    RUSH_FIRSTS,
    {
      key: "brokenTackles",
      short: "Broke",
      said: "Broken tackles",
      explain: "Tackles he broke while carrying the ball.",
    },
    {
      key: "afterContact",
      short: "Contact",
      said: "Yards after contact",
      explain: "Rushing yards he gained after a defender first hit him.",
    },
    CARRY_SHARE,
  ],
};
const MORE_PASSING: Group = {
  label: "Passing",
  columns: [
    basic("attempts", "Passes he threw."),
    {
      key: "yardsAttempt",
      short: "Y/Att",
      said: "Yards a pass",
      explain: "Passing yards for each pass thrown.",
      tries: "passes",
      as: "one",
    },
    {
      key: "completionRate",
      short: "Cmp %",
      said: "Passes completed, percent",
      noun: "completions in 100",
      explain: "Passes caught out of every 100 he threw.",
      tries: "passes",
      as: "percent",
    },
    {
      key: "tdRate",
      short: "TD %",
      said: "Touchdown passes, percent",
      noun: "touchdowns in 100 passes",
      explain: "Touchdown passes for every 100 passes.",
      tries: "passes",
      as: "percent",
    },
    {
      key: "intRate",
      short: "Int %",
      said: "Interceptions, percent",
      noun: "interceptions in 100 passes",
      explain: "Interceptions for every 100 passes.",
      tries: "passes",
      as: "percent",
    },
    {
      key: "sacks",
      short: "Sack",
      said: "Sacks taken",
      explain: "Times he was tackled behind the line before he could throw.",
    },
    basic("nearGoal", "Carries inside the 20."),
  ],
};
const MORE_ALL: Group = {
  label: "Share and first downs",
  columns: [TARGET_SHARE, CARRY_SHARE, CATCH_FIRSTS, RUSH_FIRSTS],
};

function moreFor(position: Position): readonly Group[] {
  if (position === "QB") return [FIRST, MORE_PASSING];
  if (position === "WR" || position === "TE") return [FIRST, MORE_CATCHING];
  if (position !== "RB") return [FIRST, MORE_ALL];
  return [FIRST, MORE_RUSHING, { label: "Receiving", columns: [TARGET_SHARE] }];
}

/** The groups in the order a position is read: a passer's table begins with passing. */
export function groupsFor(position: Position, more = false): readonly Group[] {
  if (more) return moreFor(position);
  if (position === "WR" || position === "TE") return [FIRST, RECEIVING, RUSHING, PASSING, USE];
  if (position === "RB" || position === "FLEX") return [FIRST, RUSHING, RECEIVING, PASSING, USE];
  return [FIRST, PASSING, RUSHING, RECEIVING, USE];
}

const BASIC: readonly Column[] = groupsFor("all").flatMap((group) => group.columns);
const EXTRA = [MORE_CATCHING, MORE_RUSHING, MORE_PASSING]
  .flatMap((group) => group.columns)
  .filter((column) => BASIC.every((other) => other.key !== column.key));

/** Every number the page knows, once each. */
export const COLUMNS: readonly Column[] = [...BASIC, ...EXTRA];

export function valueOf(row: StatRowOut, key: Exclude<Key, "name">): number | null {
  const found = key in row ? row[key as keyof StatRowOut] : row.more?.[key as keyof MoreOut];
  return typeof found === "number" ? found : null;
}

/** Whether this number is a rate of too few tries to say much. */
export function isFew(row: StatRowOut, key: Key): boolean {
  const tries = COLUMNS.find((column) => column.key === key)?.tries;
  return tries !== undefined && (row.more?.few.includes(tries) ?? false);
}

export const isKey = (word: string): word is Key =>
  word === "name" || COLUMNS.some((column) => column.key === word);

/** The words of a column, for "At least 10 carries". */
export const saidOf = (key: Key): string =>
  COLUMNS.find((column) => column.key === key)?.said ?? "Name";

/** The rows in this order. A rate of few tries comes after the others, and a number that
 * isn't known goes last, whichever way. */
export function sorted(rows: readonly StatRowOut[], key: Key, dir: Dir): readonly StatRowOut[] {
  const sign = dir === "up" ? 1 : -1;
  const level = (a: StatRowOut, b: StatRowOut): number =>
    b.points - a.points || a.name.localeCompare(b.name);
  return [...rows].sort((a, b) => {
    if (key === "name") return sign * a.name.localeCompare(b.name) || level(a, b);
    const one = valueOf(a, key);
    const two = valueOf(b, key);
    if (one === null || two === null) {
      return Number(one === null) - Number(two === null) || level(a, b);
    }
    return Number(isFew(a, key)) - Number(isFew(b, key)) || sign * (one - two) || level(a, b);
  });
}

/** A name with the letters that typing it takes. */
const plain = (words: string): string =>
  words
    .normalize("NFD")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");

export interface Kept {
  readonly q: string;
  /** At least this much of the sorted column; `null` for any. */
  readonly min: number | null;
  readonly sort: Key;
}

/** Those the search and "At least" leave. A number we don't have is not at least anything. */
export function filtered(rows: readonly StatRowOut[], kept: Kept): readonly StatRowOut[] {
  const { min, sort } = kept;
  const wanted = plain(kept.q);
  return rows.filter((row) => {
    if (wanted !== "" && !plain(row.name).includes(wanted)) return false;
    if (min === null || sort === "name") return true;
    const value = valueOf(row, sort);
    return value !== null && value >= min;
  });
}

/** A number as the table writes it; a dash for one we don't have. */
export function shownValue(key: Exclude<Key, "name">, value: number | null): string {
  if (value === null) return "–";
  if (key === "points") return value.toFixed(1);
  const as = COLUMNS.find((column) => column.key === key)?.as;
  if (as === "one") return value.toFixed(1);
  return key === "snaps" || as === "percent" ? `${value}%` : String(value);
}

/** A spreadsheet runs a cell that starts like this; an apostrophe makes it plain text. */
const FORMULA = /^[=+\-@\t\r]/;

function cell(value: string | number | null): string {
  if (value === null) return "";
  if (typeof value === "number") return String(value);
  const safe = FORMULA.test(value) ? `'${value}` : value;
  return /[",\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
}

/** The rows on the screen as `.csv`; a number we don't have is an empty cell. */
export function csvOf(rows: readonly StatRowOut[], position: Position, more = false): string {
  const groups = groupsFor(position, more);
  const columns = groups.flatMap((group) => group.columns);
  const head = ["Player", "Position", "Team", ...columns.map((column) => column.said)];
  const lines = rows.map((row) => [
    row.name,
    row.position,
    row.team,
    ...columns.map((column) => valueOf(row, column.key)),
  ]);
  return "\uFEFF" + [head, ...lines].map((line) => line.map(cell).join(",")).join("\r\n");
}
