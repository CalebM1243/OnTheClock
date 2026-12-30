/**
 * The chance through the day as a line: every look this device has had at it since the
 * first one today (chance-seen.ts). Where nobody was looking it is dotted and faint: a
 * straight guess between two looks, not something seen. The words under it say where it
 * started and how low and high it went, which is also all a screen reader gets.
 */
import type { JSX } from "preact";

import { clock } from "../core/clock";
import { AWAY_MS, type Look, WORTH_SAYING } from "./chance-seen";
import { chance } from "./lineup-words";

/** Fewer looks than this, or less time than {@link SHORTEST_MS}, is not a line yet. */
export const FEWEST_LOOKS = 3;
export const SHORTEST_MS = 10 * 60 * 1000;

const WIDTH = 300;
const HEIGHT = 56;
/** Room for the line's own thickness at 0% and at 100%. */
const EDGE = 3;

const pct = (value: number): number => Math.round(value * 100);

/** Whether the looks are worth a line: enough of them, over enough time, and a move a
 * person would call a move. */
export function worthLine(looks: readonly Look[]): boolean {
  const first = looks[0];
  const last = looks.at(-1);
  if (first === undefined || last === undefined || looks.length < FEWEST_LOOKS) return false;
  const shown = looks.map(([, value]) => pct(value));
  return (
    last[0] - first[0] >= SHORTEST_MS && Math.max(...shown) - Math.min(...shown) >= WORTH_SAYING
  );
}

/** The looks in runs with nobody away for long inside one. */
export function runsOf(looks: readonly Look[], away = AWAY_MS): readonly (readonly Look[])[] {
  const runs: Look[][] = [];
  for (const look of looks) {
    const run = runs.at(-1);
    const last = run?.at(-1);
    if (run === undefined || last === undefined || look[0] - last[0] >= away) runs.push([look]);
    else run.push(look);
  }
  return runs;
}

/** Where a look stands in the drawing, as "x y": time across, the chance up. */
export function placer(looks: readonly Look[]): (look: Look) => string {
  const first = looks[0]?.[0] ?? 0;
  const span = Math.max(1, (looks.at(-1)?.[0] ?? 0) - first);
  return ([when, value]) => {
    const x = ((when - first) / span) * WIDTH;
    const y = EDGE + (1 - Math.min(1, Math.max(0, value))) * (HEIGHT - 2 * EDGE);
    return `${x.toFixed(1)} ${y.toFixed(1)}`;
  };
}

/** The line's path: a stroke per run. A run of one look is a stroke of no length, which the
 * round line ends draw as a dot. */
export function linePath(looks: readonly Look[], away = AWAY_MS): string {
  const at = placer(looks);
  return runsOf(looks, away)
    .map((run) => `M${run.map(at).join("L")}${run.length === 1 ? "h0" : ""}`)
    .join("");
}

/** The stretches nobody watched, from the last look before to the first after: drawn
 * dotted and faint, to carry the eye across without claiming what happened there. */
export function awayPath(looks: readonly Look[], away = AWAY_MS): string {
  const at = placer(looks);
  const runs = runsOf(looks, away);
  return runs
    .slice(1)
    .map((run, index) => {
      const from = runs[index]?.at(-1);
      const to = run[0];
      return from === undefined || to === undefined ? "" : `M${at(from)}L${at(to)}`;
    })
    .join("");
}

/** "Started 55% at 11:40 AM · low 31% at 2:15 PM · high 78% at 4:02 PM". The low and the
 * high are left out when they are where it started or where it is now, and the start when
 * the card already says it (`startSaid`: "up from 55% at 11:40 AM"). */
export function lineWords(
  looks: readonly Look[],
  startSaid = false,
  when: (at: number) => string = (at) => clock(new Date(at)),
): string {
  const first = looks[0];
  const last = looks.at(-1);
  if (first === undefined || last === undefined) return "";
  const said = (look: Look): string => `${chance(look[1])} at ${when(look[0])}`;
  const inner = looks.slice(1, -1);
  const ends = [pct(first[1]), pct(last[1])];
  const low = inner.reduce<Look | null>(
    (found, look) => (found === null || look[1] < found[1] ? look : found),
    null,
  );
  const high = inner.reduce<Look | null>(
    (found, look) => (found === null || look[1] > found[1] ? look : found),
    null,
  );
  const parts = startSaid ? [] : [`started ${said(first)}`];
  if (low !== null && pct(low[1]) < Math.min(...ends)) parts.push(`low ${said(low)}`);
  if (high !== null && pct(high[1]) > Math.max(...ends)) parts.push(`high ${said(high)}`);
  const words = parts.join(" \u00b7 ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The drawing alone. `away`: a longer stretch than this had nobody looking. `marks`: times
 * to tick across it. `turn`: the look to ring. */
export function Drawing(props: {
  readonly looks: readonly Look[];
  readonly away?: number;
  readonly marks?: readonly number[];
  readonly turn?: Look | null;
}): JSX.Element | null {
  const { looks, away, turn } = props;
  const last = looks.at(-1);
  if (last === undefined) return null;
  const at = placer(looks);
  return (
    <svg
      class="otl-trail-line"
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <path class="otl-trail-even" d={`M0 ${HEIGHT / 2}H${WIDTH}`} />
      {props.marks?.map((when) => (
        <path key={when} class="otl-trail-mark" d={`M${at([when, 0])}v-8`} />
      ))}
      <path class="otl-trail-away" d={awayPath(looks, away)} />
      <path class="otl-trail-path" d={linePath(looks, away)} />
      {turn ? <path class="otl-trail-turn" d={`M${at(turn)}h0`} /> : null}
      <path class="otl-trail-now" d={`M${at(last)}h0`} />
    </svg>
  );
}

/** The line and its words, or nothing while the looks aren't worth one. */
function Seen(props: {
  readonly looks: readonly Look[];
  readonly startSaid: boolean;
}): JSX.Element {
  const words = lineWords(props.looks, props.startSaid);
  return (
    <>
      <Drawing looks={props.looks} />
      {words !== "" && <p class="otl-trail-words">{words}</p>}
    </>
  );
}

/** This device's line of the day. `small`: the Lineup tab's card, which leaves the day's
 * story to This week. `bare`: inside a box of the caller's. */
export function ChanceLine(props: {
  readonly looks: readonly Look[];
  readonly small?: boolean | undefined;
  /** The card already says where the day started. */
  readonly startSaid?: boolean;
  readonly bare?: boolean;
}): JSX.Element | null {
  const { looks } = props;
  if (props.small === true || !worthLine(looks)) return null;
  const seen = <Seen looks={looks} startSaid={props.startSaid === true} />;
  return props.bare === true ? seen : <div class="otl-trail">{seen}</div>;
}
