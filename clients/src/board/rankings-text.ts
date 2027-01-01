/**
 * A person's own rankings, pasted or read from a .csv or .txt file (issue #2069): the lines
 * as names, the names matched to the Board's list, and what saving them would change. Only
 * the order of My list and the star of a player without a tag ever change. Plain functions,
 * no browser; the text never leaves the page.
 */
import type { BoardPlayer, NoteOut } from "../core/api.gen";
import { searchForm } from "../core/finder";
import { inOrder } from "../core/list-order";
import { LIST_TAGS, STAR_TAG } from "../core/my-list";
import { MAX_NOTES } from "./notes-file";

export const MAX_PASTE_BYTES = 200_000;

export interface Ranked {
  /** The line as written, to show when it can't be placed. */
  readonly line: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}

export const CLUBS = new Set(
  (
    "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX JAC KC LAC LAR LA LV MIA " +
    "MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS WSH FA"
  ).split(" "),
);
const SAME_TEAM: Record<string, string> = { JAC: "JAX", WSH: "WAS", LA: "LAR" };
export const POSITION = /^(QB|RB|WR|TE|K|PK|DEF|DST|D\/ST)\d*$/i;
const HEADING = /^(tier|round)\b[\s:#-]*\d*\s*:?$/i;

export const teamOf = (text: string): string => SAME_TEAM[text] ?? text;
export const positionOf = (text: string): string => {
  const plain = text.replace(/\d+$/, "").toUpperCase();
  if (plain === "PK") return "K";
  return plain === "DST" || plain === "D/ST" ? "DEF" : plain;
};

/** One line's cells; a quoted cell keeps its commas, and "" inside it is one quote. */
function cells(line: string): string[] {
  const at = ["\t", ";", ","].find((mark) => line.replace(/"[^"]*"/g, "").includes(mark));
  if (at === undefined) return [line.trim().replace(/^"(.*)"$/, "$1")];
  const found = line.matchAll(new RegExp(`(?:^|${at})\\s*("(?:[^"]|"")*"|[^${at}]*)`, "g"));
  return [...found].map((m) => {
    const cell = (m[1] ?? "").trim();
    return cell.startsWith('"') ? cell.slice(1, -1).replace(/""/g, '"').trim() : cell;
  });
}

interface Columns {
  readonly name: number;
  readonly position: number;
  readonly team: number;
}

/** The columns a header row names; `null` when the line is not a header. */
function header(row: readonly string[]): Columns | null {
  if (row.length === 0) return null;
  const at = (wanted: RegExp): number => row.findIndex((cell) => wanted.test(cell.trim()));
  const name = at(/^(overall )?(player|name)( name)?$|^full name$/i);
  if (name < 0) return null;
  return { name, position: at(/^pos(ition)?$/i), team: at(/^(team|club|tm)$/i) };
}

/** A name without what rank lists write around it: "3. Jo Li RB1 (SF - 9)" is "Jo Li". */
function bare(cell: string): Omit<Ranked, "line"> {
  let position: string | null = null;
  let team: string | null = null;
  const take = (word: string): boolean => {
    if (POSITION.test(word)) position ??= positionOf(word);
    else if (CLUBS.has(word)) team ??= teamOf(word);
    else return /^(\$?\d+|bye:?|[-–|*])$/i.test(word);
    return true;
  };
  const words = cell
    // "1.01" is a pick as drafts write it: round, then place in it.
    .replace(/^\s*\d+\.\d+\s+|^\s*\d+\s*[.):-]?\s+|^\s*\d+[.):]\s*/, "")
    .replace(/[([]([^)\]]*)[)\]]/g, (_, inside: string) => {
      inside.split(/[\s,/|–-]+/).forEach(take);
      return " ";
    })
    .split(/\s+/)
    .filter((word) => word !== "");
  // A position before the name ("RB1 Bijan Robinson"), then what follows it.
  while (words.length > 1 && POSITION.test(words[0] as string)) take(words.shift() as string);
  // From the end, and never the last word: "SF" alone is a defense's name.
  while (words.length > 1 && take(words.at(-1) as string)) words.pop();
  return { name: words.join(" "), position, team };
}

function lineOf(line: string, row: readonly string[], columns: Columns | null): Ranked | null {
  const rest = row.map((cell) => cell.trim());
  const named = columns ? (rest[columns.name] ?? "") : rest.find(isName);
  if (named === undefined || !/\p{L}/u.test(named)) return null;
  const read = bare(named);
  if (read.name === "") return null;
  // Without a header, any other cell may say them, as in "Jo Li, WR - KC".
  const others = columns
    ? []
    : rest.filter((c) => c !== named).flatMap((c) => c.split(/[\s|()–-]+/));
  const position = columns ? rest[columns.position] : others.find((w) => POSITION.test(w));
  const team = columns ? rest[columns.team] : others.find((w) => CLUBS.has(w));
  return {
    line: line.trim(),
    name: read.name,
    position: position && POSITION.test(position) ? positionOf(position) : read.position,
    team: team ? teamOf(team.toUpperCase()) : read.team,
  };
}

/** Whether a cell could be the player: words, not a rank, a position, a club or a bye. */
function isName(cell: string): boolean {
  return /\p{L}.*\p{L}/u.test(cell) && !POSITION.test(cell) && !/^bye\b/i.test(cell);
}

/** The players of a text, one a line, in its order. Headings and blank lines are passed by. */
export function readRankings(text: string): Ranked[] {
  const lines = text.replace(/^\uFEFF/, "").split(/\r\n?|\n/);
  const out: Ranked[] = [];
  let columns: Columns | null = null;
  for (const line of lines) {
    if (line.trim() === "" || HEADING.test(line.replace(/[,;\t"]+/g, " ").trim())) continue;
    const row = cells(line);
    const named: Columns | null = out.length === 0 && columns === null ? header(row) : null;
    if (named) columns = named;
    else {
      const read = lineOf(line, row, columns);
      if (read) out.push(read);
    }
  }
  return out;
}

/** Why a file can't be read, or `null` when it can. */
export function fileProblem(size: number, text: string): string | null {
  if (size > MAX_PASTE_BYTES) return "That file is over 200 kB. Nothing was changed.";
  // A zero byte or many characters that didn't decode: a spreadsheet's own file, a picture.
  if (text.includes("\u0000") || (text.match(/\uFFFD/g)?.length ?? 0) > 20)
    return "That file isn't plain text. Save it as .csv or .txt. Nothing was changed.";
  return null;
}

const key = (name: string): string => searchForm(name).replace(/ /g, "");

/** The defenses a club's name alone can mean: "49ers", "SF" or "San Francisco". */
function defenses(line: Ranked, players: readonly BoardPlayer[]): BoardPlayer[] {
  const wanted = key(line.name.replace(/\b(d\/st|dst|def|defense)\b/gi, ""));
  return players.filter((p) => {
    if (p.position !== "DEF") return false;
    const words = p.name.split(" ");
    const names = [p.name, words.at(-1) ?? "", words.slice(0, -1).join(" "), p.team ?? ""];
    return names.some((name) => name !== "" && key(name) === wanted);
  });
}

/** Who a line can mean: one, or several that the person has to choose between. */
export function candidates(line: Ranked, players: readonly BoardPlayer[]): BoardPlayer[] {
  const wanted = key(line.name);
  let found = players.filter((p) => key(p.name) === wanted);
  if (found.length === 0) found = defenses(line, players);
  // Position, then club, settle two of one name; neither rules out the only one.
  for (const fits of [
    (p: BoardPlayer) => p.position === line.position,
    (p: BoardPlayer) => teamOf(p.team ?? "") === line.team,
  ]) {
    const narrowed = found.filter(fits);
    if (narrowed.length > 0) found = narrowed;
  }
  return found;
}

export interface Matched {
  readonly line: Ranked;
  /** The player, or `null` when the person has to say. */
  readonly playerId: string | null;
  readonly maybe: readonly BoardPlayer[];
}

export function matchRankings(
  lines: readonly Ranked[],
  players: readonly BoardPlayer[],
): Matched[] {
  return lines.map((line) => {
    const maybe = candidates(line, players);
    return {
      line,
      playerId: maybe.length === 1 ? (maybe[0] as BoardPlayer).playerId : null,
      maybe,
    };
  });
}

export interface PasteNote {
  readonly playerId: string;
  readonly tag: NoteOut["tag"];
  readonly note: string;
}

export interface PastePlan {
  /** The stars to save: players without a tag, their notes as they are. */
  readonly star: readonly PasteNote[];
  /** My list's order afterwards. */
  readonly order: readonly string[];
  /** Pasted players tagged so that they are not on My list: left alone. */
  readonly tagged: number;
  /** Pasted players left out because the account can hold no more. */
  readonly over: number;
}

const listed = (note: NoteOut | undefined): boolean =>
  note?.tag !== undefined && note.tag !== null && LIST_TAGS.includes(note.tag);

/** My list's players in the order shown now. */
export function listNow(notes: ReadonlyMap<string, NoteOut>, order: readonly string[]): string[] {
  const ids = [...notes.values()].filter((n) => listed(n)).map((n) => n.playerId);
  return inOrder(ids, order, (id) => id);
}

export function planPaste(
  found: readonly string[],
  notes: ReadonlyMap<string, NoteOut>,
  order: readonly string[],
  how: "replace" | "after",
): PastePlan {
  const star: PasteNote[] = [];
  const pasted: string[] = [];
  let room = MAX_NOTES - notes.size;
  let tagged = 0;
  let over = 0;
  for (const playerId of new Set(found)) {
    const note = notes.get(playerId);
    if (listed(note)) pasted.push(playerId);
    else if (note?.tag) tagged += 1;
    else if (note === undefined && room <= 0) over += 1;
    else {
      if (note === undefined) room -= 1;
      star.push({ playerId, tag: STAR_TAG, note: note?.note ?? "" });
      pasted.push(playerId);
    }
  }
  const before = listNow(notes, order);
  const first = how === "replace" ? pasted : before;
  const rest = how === "replace" ? before : pasted;
  return { star, order: [...first, ...rest.filter((id) => !first.includes(id))], tagged, over };
}
