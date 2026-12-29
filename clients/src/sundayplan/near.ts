/**
 * "Turn this on" (issue #2874): the game on in which a starter of yours, or against you, is
 * near the goal line goes to the top of the games on. It stays there for a minute, so the
 * list doesn't flicker. The order of the rest is not touched.
 */
import { useEffect, useRef, useState } from "preact/hooks";

import type { NflGameOut } from "../core/api.gen";
import { CLOCK_KEPT_MS } from "../league/clock-line";
import type { Drive } from "../league/goal-line";
import { ruledOut, type GameRow, type Man, type Slot } from "./model";

const SCORERS = new Set(["QB", "RB", "WR", "TE", "K"]);
export const STAYS_MS = 60_000;

const playing = (game: NflGameOut): boolean => game.state === "on" && game.time !== "Half";

/** Whether he is on the field with the ball; a defense never is, nor one ruled out. */
export function driveFor(man: Man, game: NflGameOut): Drive | undefined {
  const { position, team, injury } = man.player;
  if (!playing(game) || team === null || game.ball !== team) return undefined;
  if (position === null || !SCORERS.has(position) || ruledOut(injury)) return undefined;
  return game.redZone ? "near" : "ball";
}

/** Who to turn a game on for: yours before one against you, the best expected first. */
export function nearMan(row: GameRow): Man | undefined {
  const near = row.men.filter((man) => driveFor(man, row.game) === "near");
  return near.find((man) => man.side !== "against") ?? near[0];
}

/** When a read of the scores stops counting as now. */
export const staleAt = (asOf: string | null): number => Date.parse(asOf ?? "") + CLOCK_KEPT_MS;

export const isFresh = (asOf: string | null, now: number): boolean => now <= staleAt(asOf);

/** By home club, who is near now; empty once the scores were read too long ago. */
export function nearNow(rows: readonly GameRow[], fresh: boolean): ReadonlyMap<string, Man> {
  if (!fresh) return new Map();
  return new Map(
    rows.flatMap((row) => {
      const man = nearMan(row);
      return man === undefined ? [] : [[row.game.home, man] as const];
    }),
  );
}

/** The home clubs held at the top: those near now, and those near under a minute ago whose
 * game is still being played. */
export function usePinned(
  rows: readonly GameRow[],
  near: ReadonlyMap<string, Man>,
  now: number,
  stale: number,
): ReadonlySet<string> {
  const until = useRef(new Map<string, number>());
  const [, again] = useState(0);
  for (const home of near.keys()) until.current.set(home, now + STAYS_MS);
  for (const [home, end] of until.current) {
    const game = rows.find((row) => row.game.home === home)?.game;
    if (end <= now || game === undefined || !playing(game)) until.current.delete(home);
  }
  const ends = [...until.current].filter(([home]) => !near.has(home)).map(([, end]) => end);
  // The page draws again when the words go stale, though no new answer came.
  const next = Math.min(...ends, ...(near.size > 0 ? [stale + 1] : []));
  useEffect(() => {
    if (!Number.isFinite(next)) return undefined;
    const timer = setTimeout(() => again((n) => n + 1), Math.max(0, next - Date.now()));
    return () => clearTimeout(timer);
  }, [next]);
  return new Set(until.current.keys());
}

export interface Shown extends Slot {
  /** The games to turn on, over the games on. */
  readonly pinned?: true;
}

/** `slots` of the rest, with the pinned games before the first time that has one on. */
export function withPinned(
  rows: readonly GameRow[],
  pinned: ReadonlySet<string>,
  group: (rows: readonly GameRow[]) => readonly Slot[],
): readonly Shown[] {
  const top = rows.filter((row) => pinned.has(row.game.home));
  const rest: readonly Shown[] = group(rows.filter((row) => !pinned.has(row.game.home)));
  if (top.length === 0) return rest;
  const first = rest.findIndex((slot) => slot.rows.some((row) => row.game.state === "on"));
  const at = first < 0 ? 0 : first;
  return [...rest.slice(0, at), { head: "On now", rows: top, pinned: true }, ...rest.slice(at)];
}

/** "Turn this on: J. Jessup, near the goal line, on FOX". */
export const turnWords = (name: string, channel: string | null): string =>
  `Turn this on: ${name}, near the goal line${channel === null ? "" : `, on ${channel}`}`;
