/**
 * A pasted list of the picks so far, for a draft entered by hand (issue #3266): the lines
 * read, each matched to a player, and what entering them would do. Plain functions; the text
 * stays in the browser and only player ids are sent.
 */
import { CLUBS, POSITION, positionOf, teamOf } from "../board/rankings-text";
import { searchForm } from "../core/finder";

export const MAX_PASTE = 200_000;
export const MAX_LINES = 700;
export const UNLISTED = "unlisted";
/** A choice for a line that no pick should be made of. */
export const SKIP = "skip";

export interface Listed {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam: string | null;
  readonly taken: boolean;
}

export interface Open {
  readonly pickNo: number;
  readonly round: number;
  readonly roundPick: number;
  readonly team: string;
  readonly isYou: boolean;
}

export interface Line {
  /** The line as written. */
  readonly line: string;
  /** Its pick number, when it says one. */
  readonly number: number | null;
  /** Who it can mean; none: nobody on the list. */
  readonly maybe: readonly Listed[];
}

export interface Read {
  readonly lines: readonly Line[];
  /** Lines with no player on them: round titles, headings, "On the clock". */
  readonly dropped: number;
}

const NOISE =
  /on the clock|^(round|tier|rd)\b[\s:#-]*\d*\s*:?$|^(pick|overall|rk)\b.*\b(player|name)\b/i;
const ROUND_PICK = /^\s*(?:pick\s*)?#?(\d{1,2})\.(\d{1,2})(?!\d)/i;
const OVERALL = /^\s*(?:pick\s*|#)?(\d{1,3})(?=[\s.):,;|\t-]|$)/i;
const MOST_WORDS = 40;

function numberOf(line: string, teams: number): number | null {
  const placed = ROUND_PICK.exec(line);
  if (placed) {
    const [round, at] = [Number(placed[1]), Number(placed[2])];
    return round >= 1 && at >= 1 && at <= teams ? (round - 1) * teams + at : null;
  }
  const overall = OVERALL.exec(line);
  return overall && Number(overall[1]) >= 1 ? Number(overall[1]) : null;
}

/** The players by the ways a list writes them: the full name, "J. Jefferson", and a
 * defense's nickname. */
export function indexPlayers(players: readonly Listed[]): Map<string, Listed[]> {
  const index = new Map<string, Listed[]>();
  const add = (key: string, player: Listed): void => {
    if (key === "") return;
    const held = index.get(key);
    if (held === undefined) index.set(key, [player]);
    else if (!held.includes(player)) held.push(player);
  };
  for (const player of players) {
    const words = searchForm(player.name).split(" ");
    add(words.join(" "), player);
    if (player.position === "DEF") add(words.at(-1) ?? "", player);
    else if (words.length > 1) add(`${words[0]?.charAt(0)} ${words.slice(1).join(" ")}`, player);
  }
  return index;
}

interface Said {
  readonly words: readonly string[];
  readonly positions: ReadonlySet<string>;
  readonly clubs: ReadonlySet<string>;
}

function saidBy(line: string): Said {
  const parts = line.split(/[\s,;|()[\]\t/–-]+/).filter((w) => w !== "");
  return {
    words: searchForm(line.replace(/[,;|()[\]\t/]/g, " "))
      .split(" ")
      .slice(0, MOST_WORDS),
    positions: new Set(parts.filter((w) => POSITION.test(w)).map(positionOf)),
    clubs: new Set(parts.filter((w) => CLUBS.has(w)).map(teamOf)),
  };
}

/** Every listed name in the words, the longest first and none overlapping. */
function named(said: Said, index: ReadonlyMap<string, Listed[]>): Listed[][] {
  const used = new Set<number>();
  const found: Listed[][] = [];
  for (let length = 5; length >= 1; length -= 1) {
    for (let at = 0; at + length <= said.words.length; at += 1) {
      const span = Array.from({ length }, (_, i) => at + i);
      if (span.some((i) => used.has(i))) continue;
      const hit = index.get(said.words.slice(at, at + length).join(" "));
      if (hit === undefined) continue;
      span.forEach((i) => used.add(i));
      found.push(hit);
    }
  }
  return found;
}

/** Who a line can mean: position and club settle two of one name, and neither rules out
 * the only one. */
function meant(said: Said, index: ReadonlyMap<string, Listed[]>): Listed[] {
  let found = [...new Set(named(said, index).flat())];
  for (const fits of [
    (p: Listed) => p.position !== null && said.positions.has(p.position),
    (p: Listed) => said.clubs.has(teamOf(p.nflTeam ?? "")),
  ]) {
    const narrowed = found.filter(fits);
    if (narrowed.length > 0) found = narrowed;
  }
  return found;
}

/** Whether a line that names nobody listed still looks like a pick. */
function looksLikeAPick(said: Said, number: number | null): boolean {
  const names = said.words.filter(
    (w) => /\p{L}.*\p{L}/u.test(w) && !POSITION.test(w) && !CLUBS.has(w.toUpperCase()),
  );
  return names.length >= 2 || (names.length === 1 && (number !== null || said.positions.size > 0));
}

export function readPicks(text: string, players: readonly Listed[], teams: number): Read {
  const index = indexPlayers(players);
  const lines: Line[] = [];
  let dropped = 0;
  const all = text
    .slice(0, MAX_PASTE)
    .replace(/^\uFEFF/, "")
    .split(/\r\n?|\n/)
    .filter((line) => line.trim() !== "");
  for (const raw of all.slice(0, MAX_LINES)) {
    const line = raw.trim().slice(0, 200);
    const number = numberOf(line, teams);
    const said = saidBy(line.replace(ROUND_PICK, " ").replace(OVERALL, " "));
    const maybe = NOISE.test(line) ? [] : meant(said, index);
    if (maybe.length === 0 && (NOISE.test(line) || !looksLikeAPick(said, number))) dropped += 1;
    else lines.push({ line, number, maybe });
  }
  return { lines, dropped: dropped + Math.max(0, all.length - MAX_LINES) };
}

export const numbered = (lines: readonly Line[]): boolean =>
  lines.length > 0 && lines.every((line) => line.number !== null);

export interface Row {
  /** Where the line is in the list read, for a choice; null: a pick the list left out. */
  readonly at: number | null;
  readonly line: string;
  /** The pick it fills; null: it fills none. */
  readonly pick: Open | null;
  readonly playerId: string | null;
  readonly name: string;
  /** Why it fills none, or what to know about it. */
  readonly note: string | null;
  /** The players to choose between, when the person has to say. */
  readonly maybe: readonly Listed[] | null;
}

export interface Plan {
  readonly rows: readonly Row[];
  /** What to send, one player for each open pick from the first. */
  readonly playerIds: readonly string[];
  /** Lines still waiting for the person to say who. */
  readonly unsaid: number;
}

const UNKNOWN = "Someone not on the list";

function chosenFor(line: Line, choice: string | undefined): string | null {
  if (choice !== undefined) return choice;
  return line.maybe.length === 1 ? (line.maybe[0]?.playerId ?? null) : null;
}

function inOrder(
  lines: readonly Line[],
  newestFirst: boolean,
): readonly (readonly [Line, number])[] {
  const all = lines.map((line, at) => [line, at] as const);
  if (numbered(lines)) return all.sort((a, b) => (a[0].number ?? 0) - (b[0].number ?? 0));
  return newestFirst ? all.reverse() : all;
}

/** The plan as it grows, line by line. */
class Planner {
  readonly rows: Row[] = [];
  readonly playerIds: string[] = [];
  unsaid = 0;
  private readonly seen = new Set<string>();
  private readonly filled = new Set<number>();

  constructor(
    private readonly open: readonly Open[],
    private readonly byNumber: boolean,
  ) {}

  private fill(row: Omit<Row, "pick">, pick: Open, id: string): void {
    this.rows.push({ ...row, pick });
    this.playerIds.push(id);
    this.filled.add(pick.pickNo);
  }

  /** The picks before `number` that no line named: someone not on the list. */
  private leftOut(number: number): void {
    for (const pick of this.open.filter((o) => o.pickNo < number && !this.filled.has(o.pickNo))) {
      const row = { at: null, line: "", playerId: UNLISTED, name: UNKNOWN, maybe: null };
      this.fill({ ...row, note: "Missing from your list" }, pick, UNLISTED);
    }
  }

  /** Why a line fills no pick; null: it fills one. */
  private refusal(id: string | null, player: Listed | undefined, number: number): string | null {
    if (id === SKIP) return "Left out";
    if (player?.taken === true) return "Already on the board";
    if (player !== undefined && this.seen.has(player.playerId)) return "Twice in your list";
    if (!this.byNumber) return null;
    if (this.filled.has(number)) return "Two lines say this pick";
    return this.open.some((o) => o.pickNo === number) ? null : "That pick is already made";
  }

  add(line: Line, row: Omit<Row, "pick" | "note">, player: Listed | undefined): void {
    const number = line.number ?? 0;
    const refused = this.refusal(row.playerId, player, number);
    if (refused !== null) {
      this.rows.push({ ...row, pick: null, note: refused });
      return;
    }
    // A number further on leaves the picks between as someone not on the list.
    if (this.byNumber) this.leftOut(number);
    const pick = this.byNumber
      ? this.open.find((o) => o.pickNo === number)
      : this.open[this.playerIds.length];
    if (pick === undefined) {
      this.rows.push({ ...row, pick: null, note: "The draft is full" });
      return;
    }
    if (row.playerId === null) this.unsaid += 1;
    if (player !== undefined) this.seen.add(player.playerId);
    const note = row.playerId === null ? "Say who this is" : null;
    this.fill({ ...row, note }, pick, row.playerId ?? UNLISTED);
  }
}

/** What entering the lines would do, with the person's `choices` by line (a player id,
 * `unlisted` or `skip`). */
export function planPicks(
  lines: readonly Line[],
  players: readonly Listed[],
  open: readonly Open[],
  choices: ReadonlyMap<number, string>,
  newestFirst: boolean,
): Plan {
  const byId = new Map(players.map((p) => [p.playerId, p]));
  const planner = new Planner(open, numbered(lines));
  for (const [line, at] of inOrder(lines, newestFirst)) {
    const id = chosenFor(line, choices.get(at));
    const player = id === null ? undefined : byId.get(id);
    const name = player?.name ?? (id === UNLISTED ? UNKNOWN : "");
    const maybe = line.maybe.length !== 1 ? line.maybe : null;
    planner.add(line, { at, line: line.line, playerId: id, name, maybe }, player);
  }
  return { rows: planner.rows, playerIds: planner.playerIds, unsaid: planner.unsaid };
}
