/** Where a player stands this week, in words: whose he is, his game, his points or why he has
 * none. For his view (PlayerSheet.tsx) and for search, which answers with the same words. */
import type { PlayerView } from "../core/api.gen";
import { clock, weekday } from "../core/clock";
import { injuryView } from "../core/injury";
import { clockLine } from "../league/clock-line";

export interface Now {
  /** `null`: nobody has told us. */
  readonly points: number | null;
  /** `points` is his final score. */
  readonly final: boolean;
}

/** What he has in this week's game, once it has started; before that, null. */
export function nowOf(view: PlayerView): Now | null {
  const game = view.matchup;
  if (view.ahead === null || game === null || !game.started) return null;
  const { week } = view.ahead;
  if (game.scored !== null && game.scored !== undefined)
    return { points: game.scored, final: game.over && game.scoredAt === null };
  // A player nobody has: his points come with the week's own row, after the game.
  const row = view.games.find((g) => g.week === week)?.points ?? null;
  return { points: row, final: game.over && row !== null };
}

/** Ruled out before his game and nothing scored in it: the week stays empty. */
export function satOut(view: PlayerView, now: Now | null): boolean {
  const injury = injuryView(view.ahead?.player.injury);
  return injury !== null && !injury.quiet && (now?.points ?? 0) === 0;
}

/** "Fri 3:30 PM" on this device's clock. */
export function when(at: string): string {
  const time = new Date(at);
  if (Number.isNaN(time.getTime())) return "";
  return `${weekday(time)} ${clock(time)}`;
}

export function ownerWords(view: PlayerView): string | null {
  if (view.status === "yours")
    return view.ahead?.inReserve === true ? "On your team, on reserve" : "On your team";
  if (view.status === "free") return "Free in your league";
  if (view.status === "taken") return view.owner === null ? "On another team" : `On ${view.owner}`;
  return null;
}

function gameWords(view: PlayerView): string[] {
  const game = view.matchup;
  if (view.ahead !== null && view.ahead.week === view.byeWeek) return ["bye week"];
  if (game === null) return ["expected"];
  return [against(game), when(game.kickoff)].filter((part) => part !== "");
}

type Game = NonNullable<PlayerView["matchup"]>;

export interface TileWords {
  readonly value: string;
  readonly under: string[];
  readonly live?: string | undefined;
}

export const against = (game: Game): string =>
  game.opponent === null ? "" : `${game.home ? "vs" : "at"} ${game.opponent}`;

/** Once his game has started: what he has, how far it has got, and how old that is. */
function playingWords(game: Game, now: Now, team: string | null): TileWords {
  const { points, final } = now;
  // The server sends a game still on only with points read in the last few minutes.
  const stage = final || game.over ? "done" : "playing";
  const clock = clockLine(team, game.game, stage, true);
  // A line each in the narrow tile, so the score is never broken at its hyphen.
  const score = clock === null ? [] : [clock.score, clock.time];
  const live = clock?.live === true ? clock.time : undefined;
  if (points === null)
    return {
      value: game.over || clock?.live === false ? "Played" : "Playing",
      under: score.length > 0 ? score : [against(game)],
      live,
    };
  // The day goes without saying: a game is over the day it began.
  const read = game.scoredAt ? `read ${when(game.scoredAt).replace(/^\w+ /, "")}` : "";
  return {
    value: points.toFixed(1),
    under: [
      ...(score.length > 0
        ? score
        : [[final ? "final" : "so far", against(game)].filter((part) => part !== "").join(", ")]),
      read,
    ].filter((part) => part !== ""),
    live,
  };
}

/** The injured part, unless it only says the status again ("Suspended" and "Suspension"). */
export function hurtPart(part: string | null, tag: string | undefined): string | null {
  if (part === null || part === "") return null;
  const start = (word: string): string => word.slice(0, 6).toLowerCase();
  return tag !== undefined && start(part) === start(tag) ? null : part;
}

/** This week's tile: his points and his game, or, ruled out, that and why instead of a 0. */
export function nowWords(
  view: PlayerView,
  week: { readonly points: number },
  team: string | null,
): TileWords {
  const now = nowOf(view);
  if (now !== null && view.matchup !== null && !satOut(view, now))
    return playingWords(view.matchup, now, team);
  const injury = injuryView(view.ahead?.player.injury);
  if (injury === null || injury.quiet || (now === null && week.points > 0))
    return { value: week.points.toFixed(1), under: gameWords(view) };
  const part = hurtPart(view.bodyPart, injury.tag);
  return { value: injury.tag, under: part === null ? [] : [part] };
}
