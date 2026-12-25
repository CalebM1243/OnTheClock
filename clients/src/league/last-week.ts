/**
 * How your own last week ended (issue #1475), said on This week and on "Your leagues" from
 * the end of the week until the next one's first kickoff. The server says when that is and
 * whether the score is safe to say (story/last_week.py); here are the words. A guillotine
 * league has no result, only that you got through (issue #1628). Loaded by
 * news-day.ts on the days there can be something to say.
 */
import type { LastWeekAnswer, WeekStory } from "../core/api.gen";
import { LOAD_TIMEOUT_MS, request, type LeagueFetch, type Platform } from "./load";
import { gamePts } from "./pts";

export interface LastWeek {
  /** "Won 107.1 to 105.4": your score first. */
  readonly short: string;
  /** "Week 5: you won 107.1 to 105.4". */
  readonly long: string;
  /** The next week's first kickoff (ms). */
  readonly until: number;
}

/** The answer's last week, while it is still the news. */
export function lastWeekOf(story: WeekStory | LastWeekAnswer, now: number): LastWeek | null {
  const last = story.lastWeek ?? story.gotThrough;
  const until = last ? Date.parse(last.until) : NaN;
  if (!last || !(now < until)) return null;
  if ("outName" in last) {
    const [mine, theirs] = gamePts(last.points, last.outPoints);
    return {
      short: `Got through, ${mine}`,
      long: `Week ${story.week}: you got through, ${mine} points. Out: ${last.outName}, ${theirs}.`,
      until,
    };
  }
  const word = last.won === null ? "Tied" : last.won ? "Won" : "Lost";
  const score = gamePts(last.points, last.opponentPoints).join(" to ");
  return {
    short: `${word} ${score}`,
    long: `Week ${story.week}: you ${word.toLowerCase()} ${score}`,
    until,
  };
}

export interface Asked {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** Sleeper username ("" for ESPN): whose team it is. */
  readonly username: string;
}

export async function loadLastWeek(asked: Asked, now: () => number): Promise<LastWeek | null> {
  const { fetch, serverUrl, token, platform, leagueId, username } = asked;
  const who = username === "" ? "" : `?user=${encodeURIComponent(username)}`;
  // An ESPN league's story is at hand; a Sleeper one would read its whole season.
  const what = platform === "espn" ? "story" : "last-week";
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/${what}${who}`;
  // Not the recap page's own reader (story-load.ts): only one field is wanted here.
  const found = await request<LastWeek | null>(
    fetch,
    serverUrl,
    token,
    path,
    async (answer) =>
      answer.status === 200
        ? lastWeekOf((await answer.json()) as WeekStory | LastWeekAnswer, now())
        : null,
    LOAD_TIMEOUT_MS,
  );
  return found !== null && "until" in found ? found : null;
}
