/**
 * The cheat sheet as a spreadsheet (#2070): the rows the sheet already worked out, one
 * player to a line, as `.csv` text. Pure. A number that isn't known is an empty cell, never
 * 0; typed text can't run as a formula. No league, team or manager name goes in.
 */
import { callWords } from "../calls/calls";
import type { DraftContext } from "../core/api.gen";
import { tagOf, type PlayerTag } from "../core/tags";
import { WEB_TAG_WORDS } from "../core/web-tags";
import { keptWord } from "./kept";
import { shownPerPosition, tiersByPosition, type Row } from "./sheet";

export interface SheetFile {
  readonly rows: readonly Row[];
  readonly context: DraftContext;
  /** Another season's projections stand in (its injuries move nobody out of the tiers). */
  readonly standsIn: boolean;
  readonly auction: boolean;
  readonly tags: ReadonlyMap<string, PlayerTag>;
  /** The ids of "My list", in its order (#2538). */
  readonly listOrder?: readonly string[];
}

/** Excel reads a file as UTF-8 only when it starts with this mark. */
const MARK = "\uFEFF";

/** A spreadsheet runs a cell that starts like this; an apostrophe makes it plain text. */
const FORMULA = /^[=+\-@\t\r]/;

function cell(value: string | number): string {
  if (typeof value === "number") return String(value);
  const plain = FORMULA.test(value) ? `'${value}` : value;
  return /[",\r\n]/.test(plain) ? `"${plain.replaceAll('"', '""')}"` : plain;
}

/** One decimal; nothing for a number we don't have. */
const tenth = (value: number | null): string | number =>
  value === null || value === 0 ? "" : Math.round(value * 10) / 10;

/** The players of the sheet, best first: every one of a position the draft takes. */
function listed(file: SheetFile): readonly Row[] {
  const counts = shownPerPosition(file.context);
  return file.rows
    .filter((row) => row.position === null || counts[row.position] > 0)
    .sort((a, b) => b.value - a.value);
}

/** The tier each player is printed in; those the sheet doesn't print have none. */
function tierNumbers(file: SheetFile): ReadonlyMap<string, number> {
  const found = new Map<string, number>();
  for (const group of tiersByPosition(file.rows, file.context, file.standsIn)) {
    for (const tier of group.tiers) {
      for (const row of tier.rows) found.set(row.id, tier.number);
    }
  }
  return found;
}

type Column = readonly [string, (row: Row, rank: number) => string | number];

function columns(file: SheetFile, rows: readonly Row[]): readonly Column[] {
  const tiers = tierNumbers(file);
  const tag = (row: Row): string => {
    const kind = tagOf(file.tags, row.id)?.tag;
    return kind === null || kind === undefined ? "" : WEB_TAG_WORDS[kind];
  };
  const note = (row: Row): string => tagOf(file.tags, row.id)?.note ?? "";
  const prices: readonly Column[] = [
    ["Price", (row) => row.price ?? ""],
    ["Most to bid", (row) => row.bidUpTo ?? ""],
  ];
  const mine: readonly Column[] = [
    ["Your tag", tag],
    ["Your note", note],
  ];
  const calls: readonly Column[] = [
    ["Listed points", (row) => tenth(row.listedPoints ?? row.points)],
    ["Your call", (row) => (row.call === undefined ? "" : callWords(row.call))],
  ];
  const kept: readonly Column[] = [
    ["Kept", (row) => (row.kept === undefined ? "" : keptWord(row))],
  ];
  const places = new Map((file.listOrder ?? []).map((id, i) => [id, i + 1]));
  const listColumn: readonly Column[] =
    places.size === 0 ? [] : [["My list", (row) => places.get(row.id) ?? ""]];
  return [
    ["Rank", (_, rank) => rank],
    ["Player", (row) => row.name],
    ["Position", (row) => row.position ?? ""],
    ["NFL team", (row) => row.team ?? ""],
    ["Bye week", (row) => row.bye ?? ""],
    ["Tier", (row) => tiers.get(row.id) ?? ""],
    ...(rows.some((row) => row.kept !== undefined) ? kept : []),
    ["Projected points", (row) => tenth(row.points)],
    ...(rows.some((row) => row.call !== undefined) ? calls : []),
    ["Average pick", (row) => tenth(row.adp)],
    ...(file.auction ? prices : []),
    // Only for someone who has marked or written something.
    ...(rows.some((row) => tag(row) !== "" || note(row) !== "") ? mine : []),
    ...listColumn,
  ];
}

export function sheetFileText(file: SheetFile): string {
  const rows = listed(file);
  const shown = columns(file, rows);
  const lines = [
    shown.map(([name]) => cell(name)),
    ...rows.map((row, i) => shown.map(([, value]) => cell(value(row, i + 1)))),
  ];
  return MARK + lines.map((line) => line.join(",")).join("\r\n") + "\r\n";
}

/** "handcuff-cheat-sheet-2027-08-20.csv", by the day on this device. */
export function sheetFileName(at: Date): string {
  const two = (n: number): string => String(n).padStart(2, "0");
  const day = `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}`;
  return `handcuff-cheat-sheet-${day}.csv`;
}
