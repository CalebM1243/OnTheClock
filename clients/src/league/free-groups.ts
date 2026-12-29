/**
 * The order the free players stand in on the card (issue #2742). The server says who is
 * listed and what each is worth; this only groups them for "All" and puts those who are
 * done for the week at the end.
 */
import type { FreePlayerOut } from "../core/api.gen";
import { asShown, shownPoints } from "./counted";
import type { FreePosition } from "./free-load";

/** The positions in their order, with what a group of each is headed. */
export const GROUPS: readonly (readonly [FreePosition, string])[] = [
  ["QB", "Quarterbacks"],
  ["RB", "Running backs"],
  ["WR", "Receivers"],
  ["TE", "Tight ends"],
  ["K", "Kickers"],
  ["DEF", "Defenses"],
];

/** A gain under this prints as 0.0: he would not help. */
const HELPS = 0.05;

/** Whether adding him would do the team any good. */
export const helps = (row: FreePlayerOut): boolean => row.gain !== null && row.gain >= HELPS;

/** He can score no more points this week. */
export const gone = (row: FreePlayerOut): boolean => row.state === "bye" || row.state === "started";

/** The same rows, those who are done for the week last. */
export function goneLast(rows: readonly FreePlayerOut[]): readonly FreePlayerOut[] {
  return [...rows.filter((row) => !gone(row)), ...rows.filter(gone)];
}

export interface FreeGroup {
  readonly title: string;
  /** The tab that lists all of them; null for those who would help. */
  readonly position: FreePosition | null;
  readonly rows: readonly FreePlayerOut[];
}

const points = (row: FreePlayerOut): number => shownPoints(asShown(row.player));

/** Those who would help, by what they add, then each position's others by their points. */
export function freeGroups(players: readonly FreePlayerOut[]): readonly FreeGroup[] {
  const helpful = players.filter(helps).sort((a, b) => (b.gain ?? 0) - (a.gain ?? 0));
  const others = players.filter((row) => !helps(row)).sort((a, b) => points(b) - points(a));
  const groups: FreeGroup[] = [
    { title: "Would help you", position: null, rows: goneLast(helpful) },
    ...GROUPS.map(([position, title]) => ({
      title,
      position,
      rows: goneLast(others.filter((row) => row.player.position === position)),
    })),
  ];
  return groups.filter((group) => group.rows.length > 0);
}
