/**
 * What of a kept Lineup answer may still be shown, and what to say above it (issue #1360).
 * Pure: the page decides when a new read couldn't be had.
 */
import type { LineupOut, LineupPlayerOut, LineupSwapOut } from "../core/api.gen";
import { sinceText } from "../core/clock";
import { siteDown, siteWhy } from "../site/problem-words";

/** A kept lineup older than this is not shown. */
export const LINEUP_MAX_AGE_MS = 24 * 60 * 60 * 1000;

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;
/** A Tuesday at 3 AM Eastern (standard time), when one week of games is over. */
const A_TUESDAY = Date.UTC(2026, 0, 6, 8);

const weekOf = (at: number): number => Math.floor((at - A_TUESDAY) / WEEK_MS);

/** Whether two moments are in the same week of games. */
export function sameGameWeek(a: number, b: number): boolean {
  return weekOf(a) === weekOf(b);
}

function started(player: LineupPlayerOut | null, now: number): boolean {
  return typeof player?.kickoff === "string" && Date.parse(player.kickoff) <= now;
}

function open(swap: LineupSwapOut, now: number): boolean {
  return ![swap.start, swap.sit, ...swap.moves.map((m) => m.player)].some((p) => started(p, now));
}

/** The kept lineup without the changes whose games have started since; `null` when it is
 * from an earlier week. */
export function stillGood(lineup: LineupOut, savedAt: number, now: number): LineupOut | null {
  if (!sameGameWeek(savedAt, now)) return null;
  return {
    ...lineup,
    changes: lineup.changes.filter((s) => open(s, now)),
    closeCalls: lineup.closeCalls.filter((s) => open(s, now)),
    holes: lineup.holes.map((hole) =>
      hole.fix !== null && !open(hole.fix, now) ? { ...hole, fix: null } : hole,
    ),
    upside: lineup.upside !== null && !open(lineup.upside.swap, now) ? null : lineup.upside,
    rainPending: false,
  };
}

/** Whose fault a failed read is, only as far as we know it: the answer's status and the
 * server's own words (`null` status: no answer came). */
export function unreachedWords(status: number | null, detail: unknown): string {
  const down = status === null ? null : siteDown(status, detail);
  const why = siteWhy(down);
  if (why !== undefined) return why;
  return status === null ? "We can't connect right now." : "We can't get a new check right now.";
}

/** The line above a kept lineup. */
export function keptLineupText(why: string, savedAt: number, now: number): string {
  return `${why} This is your lineup check from ${sinceText(savedAt, now)}. Injuries since then are not in it.`;
}

/** `keptLineupText` for `Freshness`: without a reason, nothing answered at all. */
export function keptLineupLine(why: string | undefined, savedAt: number): string {
  return keptLineupText(why ?? unreachedWords(null, null), savedAt, Date.now());
}
