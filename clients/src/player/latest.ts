/**
 * What is new about a player, in a few words each (the player view's line under his tiles):
 * his place on his club's depth chart, how often he was added across Sleeper in the last day,
 * and how long ago Sleeper's news about him changed. Sleeper gives no headline, so none is
 * shown. No browser globals here but the clock.
 */
import type { PlayerLatest } from "../core/api.gen";

const HOUR = 3_600_000;
/** News older than this is no longer news. */
const NEWS_DAYS = 14;

/** "just now", "3h ago", "2d ago"; null when it is too old, ahead of the clock or unreadable. */
export function agoWords(at: string | null, now: number): string | null {
  const since = at === null ? Number.NaN : now - Date.parse(at);
  // A clock a little behind the server's still says "just now".
  if (!(since > -HOUR) || since > NEWS_DAYS * 24 * HOUR) return null;
  if (since < HOUR) return "just now";
  const hours = Math.floor(since / HOUR);
  return hours < 24 ? `${hours}h ago` : `${Math.floor(hours / 24)}d ago`;
}

/** The parts of the line, the one that changes least first. */
export function latestWords(
  latest: PlayerLatest | undefined,
  now: number = Date.now(),
): readonly string[] {
  if (latest === undefined) return [];
  const ago = agoWords(latest.newsAt, now);
  const adds = latest.adds !== null && latest.adds > 0 ? latest.adds : null;
  return [
    latest.depth === null ? null : `Depth chart: ${latest.depth}`,
    adds === null
      ? null
      : `Added ${adds.toLocaleString("en-US")} ${adds === 1 ? "time" : "times"} today`,
    ago === null ? null : `News ${ago}`,
  ].filter((part) => part !== null);
}
