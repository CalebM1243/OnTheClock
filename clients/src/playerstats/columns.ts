/** The table's columns, and the sorting, filtering and spreadsheet made from them. Pure. */
import type { StatRowOut } from "../core/api.gen";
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
  | "nearGoal";

export type Dir = "up" | "down";

export interface Column {
  readonly key: Exclude<Key, "name">;
  /** On the head, under its group. */
  readonly short: string;
  /** What it is, in words. */
  readonly said: string;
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

/** The groups in the order a position is read: a passer's table begins with passing. */
export function groupsFor(position: Position): readonly Group[] {
  if (position === "WR" || position === "TE") return [FIRST, RECEIVING, RUSHING, PASSING, USE];
  if (position === "RB" || position === "FLEX") return [FIRST, RUSHING, RECEIVING, PASSING, USE];
  return [FIRST, PASSING, RUSHING, RECEIVING, USE];
}

export const COLUMNS: readonly Column[] = groupsFor("all").flatMap((group) => group.columns);

export const isKey = (word: string): word is Key =>
  word === "name" || COLUMNS.some((column) => column.key === word);

/** The words of a column, for "At least 10 carries". */
export const saidOf = (key: Key): string =>
  COLUMNS.find((column) => column.key === key)?.said ?? "Name";

/** The rows in this order. A number that isn't known goes last, whichever way. */
export function sorted(rows: readonly StatRowOut[], key: Key, dir: Dir): readonly StatRowOut[] {
  const sign = dir === "up" ? 1 : -1;
  const level = (a: StatRowOut, b: StatRowOut): number =>
    b.points - a.points || a.name.localeCompare(b.name);
  return [...rows].sort((a, b) => {
    if (key === "name") return sign * a.name.localeCompare(b.name) || level(a, b);
    const one = a[key];
    const two = b[key];
    if (one === null || two === null) {
      return Number(one === null) - Number(two === null) || level(a, b);
    }
    return sign * (one - two) || level(a, b);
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
    const value = row[sort];
    return value !== null && value >= min;
  });
}

/** A number as the table writes it; a dash for one we don't have. */
export function shownValue(key: Exclude<Key, "name">, value: number | null): string {
  if (value === null) return "–";
  if (key === "points") return value.toFixed(1);
  return key === "snaps" ? `${value}%` : String(value);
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
export function csvOf(rows: readonly StatRowOut[], position: Position): string {
  const groups = groupsFor(position);
  const columns = groups.flatMap((group) => group.columns);
  const head = ["Player", "Position", "Team", ...columns.map((column) => column.said)];
  const lines = rows.map((row) => [
    row.name,
    row.position,
    row.team,
    ...columns.map((column) => row[column.key]),
  ]);
  return "\uFEFF" + [head, ...lines].map((line) => line.map(cell).join(",")).join("\r\n");
}
