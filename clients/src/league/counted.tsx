import type { JSX } from "preact";

interface Doubtful {
  readonly projected: number;
  readonly counted?: number | null;
  readonly injury: string | null;
  /** Rain is forecast at his open-air game, so the number the advice uses is lower. */
  readonly rain?: boolean;
}

/** The number the advice uses: what a doubtful player counts for, else his projection.
 * Showing it as the main number keeps "sit 16.7, start 10.4" from looking like a mistake. */
export function shownPoints(player: Doubtful): number {
  return player.counted ?? player.projected;
}

/** What he scores if he plays (and, with rain, if it is dry), beside the number the advice
 * uses: "(rain forecast, 18.0 if dry)", "(Questionable, rain forecast, 18.0 if he plays and
 * it's dry)" or "(Questionable, 12.0 if he plays)". */
export function Counted(props: {
  readonly player: Doubtful;
  /** False when the tag is already printed beside the name, so it isn't said twice. */
  readonly tag?: boolean;
  /** True where no main number stands beside it (a card): say what he counts for too. */
  readonly main?: boolean;
}): JSX.Element | null {
  const { projected, counted, injury } = props.player;
  if (counted === undefined || counted === null) return null;
  const rain = props.player.rain === true;
  const hurt = injury !== null;
  const value = projected.toFixed(1);
  const plays = !rain
    ? `${value} if he plays`
    : hurt
      ? `${value} if he plays and it's dry`
      : `${value} if dry`;
  const reason = [
    ...(hurt && props.tag !== false ? [injury] : []),
    ...(rain ? ["rain forecast"] : []),
  ];
  const body = [...reason, plays].join(", ");
  const text = props.main === true ? `${counted.toFixed(1)} this week, ${body}` : body;
  return <span class="otl-hurt"> ({text})</span>;
}

/** Says where the Lineup tab counted someone for less because of rain, with the source's
 * credit. Shown once, when any player on the page is marked down. */
export const RAIN_NOTE =
  "Rain is forecast at some games. Quarterbacks, receivers and tight ends count for 10% less there and running backs 5% less. Forecast: NOAA.";

export function RainNote(props: {
  readonly players: readonly (Doubtful | null)[];
}): JSX.Element | null {
  if (!props.players.some((p) => p !== null && p.rain === true)) return null;
  return <p class="otl-note otl-rain">{RAIN_NOTE}</p>;
}
