/**
 * How often an open Lineup or This week reads its lineup again. Outside games the usual five
 * minutes do; while the matchup is live the scores on screen should move the way they do in
 * the league's own app, so the page asks every half minute, and a page left open before a
 * kickoff asks just after it, so it turns live by itself.
 *
 * Only for a Sleeper league: the server keeps a league's scores for 20 s
 * (`LEAGUE_SECONDS`, backend/src/ontheclock/adapters/sleeper/shared.py), so a faster pace
 * would be answered with the same numbers. An ESPN league's scores are those of the last
 * visit to ESPN, and Yahoo's call limit is small: both keep the usual pace.
 */
import type { LineupOut } from "../core/api.gen";
import { POLL_MS } from "./keep-current";
import type { Platform } from "./load";
import { stageOf } from "./MatchupCard";

/** Between reads while games that count for this matchup are on. */
export const LIVE_MS = 30_000;
/** How long after a kickoff its first scores are asked for: Sleeper locks the players a
 * few seconds late. */
export const AFTER_KICKOFF_MS = 20_000;

/** Every kickoff still ahead of a player the answer names, as a time. */
function kickoffs(lineup: LineupOut): number[] {
  const seats = [...lineup.best, ...(lineup.setSeats ?? [])];
  return seats.flatMap(({ player }) => {
    const at = typeof player?.kickoff === "string" ? Date.parse(player.kickoff) : NaN;
    return Number.isNaN(at) ? [] : [at];
  });
}

/** Milliseconds until the next read of `lineup`; `null` for the usual pace. */
export function livePaceMs(lineup: LineupOut, platform: Platform, now: number): number | null {
  if (platform !== "sleeper") return null;
  if (stageOf(lineup) === "live") return LIVE_MS;
  const times = kickoffs(lineup);
  // A game of his began a moment ago and the answer doesn't count it yet: it soon will.
  if (times.some((at) => at <= now && now - at < POLL_MS)) return LIVE_MS;
  // The next kickoff falls before the usual read would: ask just after it.
  const wait = Math.min(...times.filter((at) => at > now)) + AFTER_KICKOFF_MS - now;
  return wait < POLL_MS ? wait : null;
}

/** How the scores on screen stay current, as the end of "…and their scores count". */
export const liveWords = (platform: Platform | undefined): string =>
  platform === "sleeper"
    ? ", read again every half minute while your games are on"
    : "; refresh for the newest";
