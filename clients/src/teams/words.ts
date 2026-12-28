/** The team page's words for games, injuries and the list's age. */
import type { ComingGameOut, SpotOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export const GROUP_TITLES: Readonly<Record<string, string>> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
  K: "Kickers",
};

/** "vs SF" at home, "@ BUF" away. */
export const opponentWords = (game: ComingGameOut): string =>
  `${game.home ? "vs" : "@"} ${game.opponent}`;

/** "Sun, Sep 13, 1:00 PM" on this device's clock; "" for a time we can't read. */
export function kickoffWords(at: string): string {
  const time = new Date(at);
  if (Number.isNaN(time.getTime())) return "";
  return time.toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function readWords(at: string | null, now: number): string {
  if (at === null) return "We're still reading the player list. Try again in a minute.";
  const time = new Date(at);
  if (Number.isNaN(time.getTime())) return "";
  const today = time.toDateString() === new Date(now).toDateString();
  const clock = time.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const day = today
    ? "today"
    : time.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return `Player list read ${day} at ${clock}. A change since then may not show.`;
}

/** "2nd RB": the place a player holds at his position on the chart. */
export const depthWords = (player: SpotOut, position: string): string =>
  `${ordinal(player.place)} ${position}`;
