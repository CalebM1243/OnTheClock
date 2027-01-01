/**
 * How his average pick has moved over the days the server has kept (issue #2117), in the
 * Board's player view. Asked for when the view opens; nothing is shown when that fails or
 * there are too few days. Early is at the top: a smaller number is a better place.
 */
import { createContext, type JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { AveragePicks, DayPlace } from "../core/api.gen";
import { loadAveragePicks, type BoardFetch } from "./load";
import { roundPick } from "./model";

export const PickSource = createContext<{
  readonly fetch: BoardFetch;
  readonly serverUrl: string;
  readonly token: string;
} | null>(null);

const FEWEST_DAYS = 5;
const STILL_DAYS = 30;
const DAY_MS = 86_400_000;

const WIDE = 300;
const HIGH = 72;
const EDGE = 5;

const CSS = `
.otv .otv-picks h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv .otv-picks p { margin-top: var(--ot-space-1); }
.otv .otv-picks figure { margin: var(--ot-space-2) 0 0; }
.otv-picks svg { display: block; width: 100%; height: auto; }
.otv-picks polyline { fill: none; stroke: var(--ot-text); stroke-width: 1.5; }
.otv-picks circle { fill: var(--ot-text); }
.otv-picks figcaption, .otv-picks small { display: flex; justify-content: space-between; gap: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
`;

/** "Aug 3". */
function dayWords(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

const dayNumber = (day: string): number => Date.parse(`${day}T00:00:00Z`) / DAY_MS;

/** Whether he has stayed within a pick of one place for the last 30 days. */
function still(days: readonly DayPlace[]): boolean {
  const newest = dayNumber(days.at(-1)?.day ?? "");
  if (newest - dayNumber(days[0]?.day ?? "") < STILL_DAYS) return false;
  const lately = days.filter((d) => newest - dayNumber(d.day) <= STILL_DAYS).map((d) => d.place);
  return Math.max(...lately) - Math.min(...lately) < 1;
}

/** "Going 13 picks earlier than on Aug 3." */
export function pickSentence(days: readonly DayPlace[]): string {
  if (still(days)) return `Hasn't moved in ${STILL_DAYS} days.`;
  const first = days[0];
  const last = days.at(-1);
  if (first === undefined || last === undefined) return "";
  const moved = Math.round(first.place - last.place);
  const since = dayWords(first.day);
  if (moved === 0) return `Going about where he was on ${since}.`;
  const n = Math.abs(moved);
  return `Going ${n} pick${n === 1 ? "" : "s"} ${moved > 0 ? "earlier" : "later"} than on ${since}.`;
}

function Chart(props: {
  readonly days: readonly DayPlace[];
  readonly teams: number;
  readonly said: string;
}): JSX.Element {
  const { days, teams } = props;
  const from = dayNumber(days[0]?.day ?? "");
  const span = dayNumber(days.at(-1)?.day ?? "") - from || 1;
  const places = days.map((d) => d.place);
  const best = Math.min(...places);
  const range = Math.max(...places) - best || 1;
  const x = (d: DayPlace): number => EDGE + ((dayNumber(d.day) - from) / span) * (WIDE - 2 * EDGE);
  const y = (d: DayPlace): number => EDGE + ((d.place - best) / range) * (HIGH - 2 * EDGE);
  const at = (d: DayPlace): string => `${dayWords(d.day)}: ${roundPick(d.place, teams)}`;
  const first = days[0] as DayPlace;
  const last = days.at(-1) as DayPlace;
  const top = days.find((d) => d.place === best) as DayPlace;
  return (
    <figure>
      <small aria-hidden="true">↑ earlier</small>
      <svg viewBox={`0 0 ${WIDE} ${HIGH}`} role="img" aria-label={props.said}>
        <polyline points={days.map((d) => `${x(d)},${y(d)}`).join(" ")} />
        <circle cx={x(last)} cy={y(last)} r="3" />
      </svg>
      <figcaption>
        <span>{at(first)}</span>
        {top.place < first.place && top.place < last.place && <span>Best {at(top)}</span>}
        <span>{at(last)}</span>
      </figcaption>
    </figure>
  );
}

export function AveragePickLine(props: {
  readonly playerId: string;
  readonly list: string;
  readonly teams: number;
}): JSX.Element | null {
  const { playerId, list, teams } = props;
  const source = useContext(PickSource);
  const [got, setGot] = useState<AveragePicks | null>(null);
  useEffect(() => {
    if (source === null) return undefined;
    let live = true;
    void loadAveragePicks(source.fetch, source.serverUrl, source.token, playerId, list).then(
      (result) => {
        if (live && result.kind === "ok") setGot(result.value);
      },
    );
    return () => {
      live = false;
    };
  }, [playerId, list]);
  const first = got?.days[0];
  if (got === null || first === undefined || got.days.length < FEWEST_DAYS) return null;
  const sentence = pickSentence(got.days);
  const late =
    got.since !== null && got.since < first.day
      ? ` Not in the first 400 before ${dayWords(first.day)}.`
      : "";
  const flat = still(got.days);
  return (
    <section class="otv-picks">
      <style>{CSS}</style>
      <h3>Average pick</h3>
      <p>{sentence + late}</p>
      {!flat && <Chart days={got.days} teams={teams} said={sentence} />}
    </section>
  );
}
