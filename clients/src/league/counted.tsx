import type { JSX } from "preact";

import { GAME_WEATHER } from "../site/links-to";
import type { LineupPlayerOut } from "../core/api.gen";

interface Doubtful {
  readonly projected: number;
  readonly counted?: number | null;
  readonly injury: string | null;
  /** Rain is forecast at his open-air game, so the number the advice uses is lower. */
  readonly rain?: boolean;
  /** ESPN leagues: his status is not the one ESPN gave when it was read. */
  readonly statusChanged?: boolean;
}

/** A Sleeper waiver answer's player as the pages print him: with the Lineup tab's numbers
 * for this week where the server sent them (`shown`). For print only: the advice was made
 * from the plain ones. */
export function asShown<T extends Doubtful>(
  player: T & { readonly shown?: Pick<Doubtful, "projected" | "counted"> },
): T {
  if (player.shown === undefined) return player;
  return { ...player, projected: player.shown.projected, counted: player.shown.counted ?? null };
}

/** The number the advice uses: what a doubtful player counts for, else his projection.
 * Showing it as the main number keeps "sit 16.7, start 10.4" from looking like a mistake. */
export function shownPoints(player: Doubtful): number {
  return player.counted ?? player.projected;
}

/** What he scores if he plays (and, with rain, if it is dry), for beside the number the
 * advice uses: "12.0 if he plays", "rain forecast, 18.0 if dry". Null when they are one. */
export function ifHePlays(player: Doubtful): string | null {
  if (typeof player.counted !== "number") return null;
  const value = player.projected.toFixed(1);
  if (player.rain !== true) return `${value} if he plays`;
  return `rain forecast, ${value} if ${player.injury === null ? "dry" : "he plays and it's dry"}`;
}

/** How his injury status differs from the one ESPN gave when it was last read. */
export function sinceRead(player: Doubtful): string | null {
  if (player.statusChanged !== true) return null;
  return `${player.injury === null ? "cleared" : "new"} since we read ESPN`;
}

/** What stands beside his team: "4.6 pts, 7.2 if he plays". Null when there is nothing to
 * say, or only a plain number and `points` doesn't ask for it. */
export function about(player: Doubtful, points = false): string | null {
  const plays = ifHePlays(player);
  const parts = [
    points || plays !== null ? `${shownPoints(player).toFixed(1)} pts` : null,
    plays,
    sinceRead(player),
  ].filter((part) => part !== null);
  return parts.length === 0 ? null : parts.join(", ");
}

/** The likely scores, or "final" once his game is over. "3–12"; with a score below zero,
 * "-4 to 8" so the signs don't run together. */
export function range(player: LineupPlayerOut): string {
  if (typeof player.scored === "number" && player.low === player.high) return "final";
  const [a, b] = [player.low, player.high].map((v) => String(Math.round(v) || 0)) as [
    string,
    string,
  ];
  return a.startsWith("-") || b.startsWith("-") ? `${a} to ${b}` : `${a}–${b}`;
}

/** Says where the Lineup tab counted someone for less because of rain, with the source's
 * credit. Shown once, when any player on the page is marked down. */
export const RAIN_NOTE =
  "Rain is forecast at some games. Quarterbacks, receivers and tight ends count for 10% less there and running backs 5% less. Forecast: NOAA.";

export function RainNote(props: {
  readonly players: readonly (Doubtful | null)[];
}): JSX.Element | null {
  if (!props.players.some((p) => p !== null && p.rain === true)) return null;
  return (
    <p class="otl-note otl-rain">
      <a href={GAME_WEATHER}>{RAIN_NOTE}</a>
    </p>
  );
}
