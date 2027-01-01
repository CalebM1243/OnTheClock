/**
 * The order the free players stand in on the card (issues #2742, #3095): the number that is
 * shown, for this week or for the next weeks. The server says who is listed and what each is
 * worth; this only sorts them, groups them for "All" and, for this week, puts those who are
 * done at the end.
 */
import type { FreePlayerOut, FreePlayersAnswer } from "../core/api.gen";
import { keepChoice, keptChoice, oneOf } from "../site/keep-choice";
import { asShown, shownPoints } from "./counted";
import type { FreePosition } from "./free-load";
import { dayAndTime } from "./move-row";

/** Which number leads and sorts the list: this week's, or the sum over the answer's weeks
 * (this one included). */
export type FreeOrder = "week" | "ahead";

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

/** The number a row shows in this order. */
export const pointsIn = (row: FreePlayerOut, order: FreeOrder): number =>
  order === "ahead" ? row.ahead : shownPoints(asShown(row.player));

/** This week those who are done stand last; over the next weeks they are as good as anyone. */
const doneLast = (rows: readonly FreePlayerOut[], order: FreeOrder): readonly FreePlayerOut[] =>
  order === "week" ? [...rows.filter((row) => !gone(row)), ...rows.filter(gone)] : rows;

/** By the number shown, as it is printed; the other number settles a tie. */
export function inOrder(
  rows: readonly FreePlayerOut[],
  order: FreeOrder,
): readonly FreePlayerOut[] {
  const other = order === "week" ? "ahead" : "week";
  const shown = (row: FreePlayerOut): number => Number(pointsIn(row, order).toFixed(1));
  const sorted = [...rows].sort(
    (a, b) => shown(b) - shown(a) || pointsIn(b, other) - pointsIn(a, other),
  );
  return doneLast(sorted, order);
}

/** From Saturday noon, by the reader's clock, until the week's last game has begun, a pickup
 * can only still help this week; otherwise the next weeks count. `rows` with no schedule say
 * nothing of the last game, so then the days decide. */
export function ordinaryOrder(
  weeks: number,
  rows: readonly FreePlayerOut[],
  now: number,
): FreeOrder {
  if (weeks <= 1) return "week";
  const at = new Date(now);
  const day = at.getDay();
  const late = (day === 6 && at.getHours() >= 12) || day === 0 || day === 1;
  const over = rows.some((row) => row.state === "started") && !rows.some(stillPlays);
  return late && !over ? "week" : "ahead";
}

/** The order chosen by hand is kept under this name, for this visit. */
export const ORDER_KEPT = "free.order";
export const AT_ORDER = oneOf<FreeOrder | null>("week", "ahead", null);

const TAB_WISH = "free.tab";
const AT_TAB = oneOf<FreePosition | null>("QB", "RB", "WR", "TE", "K", "DEF", null);

/** The position the list is to open at, once, on a page that is still to be opened (search
 * answers "best free RB" and leads there). */
export const wishTab = (position: FreePosition): void => keepChoice(TAB_WISH, position);

export function takeTabWish(): FreePosition | null {
  const wished = keptChoice(TAB_WISH, AT_TAB, null);
  if (wished !== null) keepChoice(TAB_WISH, null);
  return wished;
}

/** The order of a list as it opens: the one chosen on this visit, or what the day asks for. */
export function listOrder(answer: FreePlayersAnswer | null, chosen: FreeOrder | null): FreeOrder {
  const weeks = answer?.weeks ?? 1;
  if (weeks <= 1) return "week";
  return chosen ?? ordinaryOrder(weeks, answer?.players ?? [], Date.now());
}

const stillPlays = (row: FreePlayerOut): boolean => row.state === "ahead";

export interface FreeGroup {
  readonly title: string;
  /** The tab that lists all of them; null for those who would help. */
  readonly position: FreePosition | null;
  readonly rows: readonly FreePlayerOut[];
}

/** Those who would help, by what they add, then each position's others by their points. */
export function freeGroups(
  players: readonly FreePlayerOut[],
  order: FreeOrder,
): readonly FreeGroup[] {
  const helpful = players.filter(helps).sort((a, b) => (b.gain ?? 0) - (a.gain ?? 0));
  const others = players.filter((row) => !helps(row));
  const groups: FreeGroup[] = [
    { title: "Would help you", position: null, rows: doneLast(helpful, order) },
    ...GROUPS.map(([position, title]) => ({
      title,
      position,
      rows: inOrder(
        others.filter((row) => row.player.position === position),
        order,
      ),
    })),
  ];
  return groups.filter((group) => group.rows.length > 0);
}

/** A game this long after its kickoff is over. */
const GAME_MS = 4 * 60 * 60 * 1000;

/** When he plays this week, in a few words; "" where the schedule isn't known. */
export function playsWhen(row: FreePlayerOut, now: number): string {
  if (row.state === "bye") return "Bye";
  if (row.kickoff === null || row.kickoff === undefined) return "";
  if (row.state === "ahead") return dayAndTime(row.kickoff);
  return now - Date.parse(row.kickoff) < GAME_MS ? "Playing now, too late for this week" : "Played";
}

/** What stands where his points would, once he can score no more of them. */
export function doneWord(row: FreePlayerOut, when: string): string {
  if (row.state === "bye") return "Bye";
  return when === "Played" || when === "" ? "Played" : "Playing";
}
