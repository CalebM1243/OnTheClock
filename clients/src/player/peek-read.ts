/** What the small card at the mouse (#2227) reads and says. Loaded with it, never by a page. */
import type { PlayerView } from "../core/api.gen";
import { loadPlayer, type LoadedPlayer, type PlayerPlace } from "./load";
import { weeksOf } from "./WeekBars";

export const READS_A_MINUTE = 30;

let reading: Promise<unknown> = Promise.resolve();
let started: number[] = [];

/** One read at a time, at most 30 a minute, and none for a name the mouse has left by the
 * time its turn comes (`still`). The answer is kept a moment for the full view. */
export function peekAt(
  place: PlayerPlace,
  playerId: string,
  still: () => boolean,
): Promise<LoadedPlayer | null> {
  const next = reading.then(() => {
    const now = Date.now();
    started = started.filter((at) => now - at < 60_000);
    if (!still() || started.length >= READS_A_MINUTE) return null;
    started.push(now);
    return loadPlayer(place, playerId, undefined, true);
  });
  reading = next;
  return next;
}

/** For tests: forget what was read this minute. */
export function forgetReads(): void {
  started = [];
}

export interface PeekFacts {
  /** "@ BUF · Sun 12:00 PM", or "Bye week". */
  readonly game: string | null;
  readonly expected: number | null;
  /** The last three games he has points for, oldest first. */
  readonly last: readonly { readonly week: number; readonly points: number }[];
}

export function factsOf(view: PlayerView, when: (at: string) => string): PeekFacts {
  const week = view.ahead?.week ?? null;
  const bye = week !== null && week === view.byeWeek;
  const match = view.matchup;
  const against =
    match === null || match.opponent === null
      ? null
      : `${match.home ? "vs" : "@"} ${match.opponent} · ${when(match.kickoff)}`;
  const last = weeksOf(view)
    .filter((w) => !w.ahead && w.live !== true && w.points !== null)
    .slice(-3)
    .map((w) => ({ week: w.week, points: w.points ?? 0 }));
  return {
    game: bye ? "Bye week" : against,
    expected: view.ahead?.weeks.find((w) => w.week === week)?.points ?? null,
    last,
  };
}
