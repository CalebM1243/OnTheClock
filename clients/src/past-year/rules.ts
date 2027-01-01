/**
 * The draft of a past year (#3108), played in the page: from the board the server sent and
 * the person's own picks it is always the same draft. The server plays it again for the
 * season (`past_year/play.py`), so the two rules must agree: `past-year-draft.test.ts` and
 * `test_past_year.py` read the same file.
 */

/** At most this many of a position on a computer team. */
const MOST: Readonly<Record<string, number>> = { QB: 2, RB: 6, WR: 6, TE: 2 };
const BASE: Readonly<Record<string, number>> = { QB: 1, RB: 2, WR: 2, TE: 1 };
const FLEX = 2;

/** What the draft needs of a board: players are places in its list. */
export interface Table {
  readonly teams: number;
  /** The person's draft spot, from 1. */
  readonly seat: number;
  readonly rounds: number;
  readonly positions: readonly string[];
  /** The order the computer teams want them in. */
  readonly room: readonly number[];
}

export interface Taken {
  readonly no: number;
  readonly round: number;
  readonly seat: number;
  /** The player's place in the board's list. */
  readonly at: number;
}

/** Whose pick it is, back and forth. */
export function seatAt(no: number, teams: number): number {
  const at = (no - 1) % teams;
  return Math.floor((no - 1) / teams) % 2 === 0 ? at + 1 : teams - at;
}

/** Whether a computer team takes this position: its starting spots first, then its bench. */
export function wants(held: Readonly<Record<string, number>>, position: string): boolean {
  const has = (p: string): number => held[p] ?? 0;
  if (has(position) >= (MOST[position] ?? 0)) return false;
  const over = (p: string): number => Math.max(0, has(p) - (BASE[p] ?? 0));
  const flexed = over("RB") + over("WR");
  const full = flexed >= FLEX && Object.entries(BASE).every(([p, most]) => has(p) >= most);
  if (full || has(position) < (BASE[position] ?? 0)) return true;
  return (position === "RB" || position === "WR") && flexed < FLEX;
}

/** Every pick up to the person's next one, or the whole draft once all theirs are in. */
export function played(table: Table, mine: readonly number[]): readonly Taken[] {
  const { teams, seat, positions } = table;
  const left = [...table.room];
  const held = Array.from({ length: teams + 1 }, (): Record<string, number> => ({}));
  const out: Taken[] = [];
  let own = 0;
  for (let no = 1; no <= teams * table.rounds; no++) {
    const whose = seatAt(no, teams);
    const team = held[whose] ?? {};
    const position = (at: number): string => positions[at] ?? "";
    const at =
      whose === seat ? mine[own++] : (left.find((p) => wants(team, position(p))) ?? left[0]);
    const place = at === undefined ? -1 : left.indexOf(at);
    if (at === undefined || place < 0) break;
    left.splice(place, 1);
    team[position(at)] = (team[position(at)] ?? 0) + 1;
    out.push({ no, round: Math.ceil(no / teams), seat: whose, at });
  }
  return out;
}
