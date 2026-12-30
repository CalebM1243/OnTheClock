/** The person's own calls on players (#3111), as the pages say them. Pure. The sums are the
 * server's (board/own_calls.py): shown here at once, and again as it counted them. */
import type { Call } from "../core/api.gen";

/** Games a listed season's points are for. */
export const GAMES = 17;

export const NO_CALL: Call = { misses: 0, better: "same" };

export const HOW_GOOD: readonly {
  readonly id: Call["better"];
  readonly times: number;
  readonly name: string;
  /** After "misses 4 games,". */
  readonly words: string;
}[] = [
  { id: "much_worse", times: 0.8, name: "A lot worse", words: "a lot worse" },
  { id: "worse", times: 0.9, name: "A bit worse", words: "a bit worse" },
  { id: "same", times: 1, name: "As listed", words: "" },
  { id: "better", times: 1.1, name: "A bit better", words: "a bit better" },
  { id: "much_better", times: 1.2, name: "A lot better", words: "a lot better" },
];

export const sameCall = (a: Call, b: Call): boolean =>
  a.misses === b.misses && a.better === b.better;

const howGood = (call: Call) => HOW_GOOD.find((h) => h.id === call.better);

/** "Misses 4 games, a bit worse"; "" for a call that says nothing. */
export function callWords(call: Call): string {
  const games = call.misses === 1 ? "1 game" : `${call.misses} games`;
  const said = [call.misses === 0 ? "" : `misses ${games}`, howGood(call)?.words ?? ""]
    .filter((part) => part !== "")
    .join(", ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

export const calledPoints = (listed: number, call: Call): number =>
  (listed * (howGood(call)?.times ?? 1) * (GAMES - call.misses)) / GAMES;

/** A player as the lists have him. */
export interface Called {
  readonly playerId: string;
  readonly position: string | null;
  readonly points: number;
  readonly injury?: string | null;
  readonly call?: Call;
  readonly listedPoints?: number;
}

export const listedOf = (player: Pick<Called, "points" | "listedPoints">): number =>
  player.listedPoints ?? player.points;

/** "RB9": his place at his position with this many points, the others as `of` has them. */
export function placeWith(
  players: readonly Called[],
  him: Called,
  points: number,
  of: (player: Called) => number,
): string {
  const ahead = players.filter(
    (p) => p.playerId !== him.playerId && p.position === him.position && of(p) > points,
  ).length;
  return `${him.position ?? "No. "}${ahead + 1}`;
}

/** "184 (listed 241)": both numbers, wherever a called player's are written. */
export const bothPoints = (player: Pick<Called, "points" | "listedPoints">): string =>
  `${player.points.toFixed(0)} (listed ${listedOf(player).toFixed(0)})`;

export const countCalls = (players: readonly Pick<Called, "call">[]): number =>
  players.filter((p) => p.call !== undefined).length;
