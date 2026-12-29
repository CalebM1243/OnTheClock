/** What a card of the NFL games page says, and the order the games stand in. */
import type { NflGameOut } from "../core/api.gen";

/** "Sunday 12:00 PM", in the reader's own time zone. */
export function kickoffHeading(kickoff: string | null): string {
  const at = kickoff === null ? Number.NaN : Date.parse(kickoff);
  if (Number.isNaN(at)) return "Time not set";
  const day = new Intl.DateTimeFormat("en-US", { weekday: "long" }).format(at);
  const time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day} ${time.format(at)}`;
}

export interface Group {
  readonly head: string;
  readonly games: readonly NflGameOut[];
}

const when = (game: NflGameOut): number => Date.parse(game.kickoff ?? "") || Infinity;

/** The games that are on first, then every kickoff time in order. */
export function grouped(games: readonly NflGameOut[]): readonly Group[] {
  const groups = new Map<string, NflGameOut[]>();
  const rank = (game: NflGameOut): number => (game.state === "on" ? 0 : 1);
  for (const game of [...games].sort((a, b) => rank(a) - rank(b) || when(a) - when(b))) {
    const head = game.state === "on" ? "On now" : kickoffHeading(game.kickoff);
    groups.set(head, [...(groups.get(head) ?? []), game]);
  }
  return [...groups].map(([head, list]) => ({ head, games: list }));
}

const OFF = { postponed: "Postponed", canceled: "Canceled" } as const;

/** Where the game stands: "Q3 4:12 · FOX", "Final", "CBS". The kickoff is the heading. */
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
