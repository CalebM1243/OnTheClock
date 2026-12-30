/** What a card of the NFL games page says, and the order the games stand in. */
import type { NflGameOut } from "../core/api.gen";
import { inGame, type Sides } from "./nfl-mine";

/** "Sunday 12:00 PM", in the reader's own time zone. */
export function kickoffHeading(kickoff: string | null): string {
  const at = kickoff === null ? Number.NaN : Date.parse(kickoff);
  if (Number.isNaN(at)) return "Time not set";
  const day = new Intl.DateTimeFormat("en-US", { weekday: "long" }).format(at);
  const time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day} ${time.format(at)}`;
}

/** "Sun 3:25 PM", in the reader's own time zone. */
export function kickoffShort(kickoff: string | null): string {
  const at = kickoff === null ? Number.NaN : Date.parse(kickoff);
  if (Number.isNaN(at)) return "Time not set";
  const day = new Intl.DateTimeFormat("en-US", { weekday: "short" }).format(at);
  const time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day} ${time.format(at)}`;
}

export interface Group {
  readonly head: "On now" | "Later" | "Final";
  readonly games: readonly NflGameOut[];
}

const when = (game: NflGameOut): number => Date.parse(game.kickoff ?? "") || Infinity;

const HEAD = {
  on: "On now",
  before: "Later",
  postponed: "Later",
  canceled: "Later",
  over: "Final",
} as const;

/** The games that are on, then those to come, then those that are over. Under each head the
 * games with a starter of either side come first, then by kickoff. */
export function grouped(games: readonly NflGameOut[], sides: Sides): readonly Group[] {
  const empty = (game: NflGameOut): number => {
    const here = inGame(sides, game.away, game.home);
    return here.mine.length + here.theirs.length === 0 ? 1 : 0;
  };
  const sorted = [...games].sort((a, b) => empty(a) - empty(b) || when(a) - when(b));
  return (["On now", "Later", "Final"] as const)
    .map((head) => ({ head, games: sorted.filter((game) => HEAD[game.state] === head) }))
    .filter((group) => group.games.length > 0);
}

const OFF = { postponed: "Postponed", canceled: "Canceled" } as const;

/** Where the game stands on its card, and the channel while it can still be watched. */
export function stateParts(game: Pick<NflGameOut, "state" | "time" | "kickoff" | "channel">): {
  readonly now: string;
  readonly channel: string | null;
} {
  if (game.state === "postponed" || game.state === "canceled")
    return { now: OFF[game.state], channel: null };
  if (game.state === "over") return { now: "Final", channel: null };
  const now = game.state === "on" ? (game.time ?? "On now") : kickoffShort(game.kickoff);
  return { now, channel: game.channel };
}

/** Where the game stands in one line: "Q3 4:12 · FOX", "Final", "CBS". The kickoff is the heading. */
export function stateWords(game: NflGameOut, scores: boolean): string {
  if (game.state === "postponed" || game.state === "canceled") return OFF[game.state];
  if (game.state === "over") return "Final";
  const now = game.state === "on" ? (game.time ?? "On now") : null;
  const said = [now, game.channel].filter((part) => part !== null).join(" · ");
  if (said !== "") return said;
  return scores ? "Not started" : "";
}

/** The club that won, `null` for a tie or a game that isn't over. */
export function winnerOf(game: NflGameOut): string | null {
  const { awayScore: a, homeScore: h } = game;
  if (game.state !== "over" || a === null || h === null || a === h) return null;
  return a > h ? game.away : game.home;
}

/** How long until the page asks again: half a minute while a game is on, else until the
 * next kickoff, an hour at most (a flexed game changes its time). */
export function askAgainIn(games: readonly NflGameOut[], now: number): number {
  const soon = 30_000;
  if (games.some((game) => game.state === "on")) return soon;
  const waits = games.filter((game) => game.state === "before").map((game) => when(game) - now);
  return Math.max(soon, Math.min(3_600_000, ...waits));
}
