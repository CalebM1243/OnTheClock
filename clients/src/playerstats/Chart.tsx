/**
 * Player stats as a chart (issue #3110): a dot for each player by two of the page's numbers,
 * a line for the usual amount, and the furthest from it named. The list under it says the
 * same in words. Fetched when the chart is first asked for, so the table stays as light.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { StatRowOut } from "../core/api.gen";
import { LIST_TAGS } from "../core/my-list";
import { bareId } from "../core/player-id";
import { fetchTags } from "../core/tags";
import type { LeagueFetch } from "../league/load";
import { Tap, TapName } from "../player/Tap";
import type { Whose } from "../rankings/whose";
import { Empty } from "../site/Empty";
import type { View } from "./address";
import {
  amount,
  BEST,
  dotsOf,
  ends,
  kept,
  lineOf,
  MEASURES,
  measureOf,
  PAIRS,
  usualWords,
  type Dot,
  type Line,
} from "./chart-math";
import { CHART_CSS } from "./chart.styles";
import type { Change } from "./Controls";
import { Plot } from "./Plot";
import { ChartShare } from "./ChartShare";

export interface ChartProps {
  readonly rows: readonly StatRowOut[];
  readonly view: View;
  readonly season: number;
  readonly scoring: string;
  readonly whose: Whose | null | undefined;
  readonly onPick: Change;
  readonly server: {
    readonly fetch: LeagueFetch;
    readonly serverUrl: string;
    readonly token: string;
  };
  /** The season before, asked for the same way; `null` when it can't be read. */
  readonly before: () => Promise<readonly StatRowOut[] | null>;
}

/** The most faces on the chart. */
export const FACES = 25;

export function StatsChart(props: ChartProps): JSX.Element {
  const { rows, view, onPick } = props;
  const dots = useMemo(
    () => dotsOf(rows, view.x, view.y, view.all),
    [rows, view.x, view.y, view.all],
  );
  const line = useMemo(() => lineOf(dots), [dots]);
  const faces = useFaces(props, dots);
  const last = useBefore(props);
  const all = useMemo(() => dotsOf(rows, view.x, view.y, true).length, [rows, view.x, view.y]);
  return (
    <section class="ots-card otpc" aria-label="Chart">
      <style>{CHART_CSS}</style>
      <Choices rows={rows} view={view} onPick={onPick} />
      {dots.length === 0 ? (
        <Empty heading="Nothing to draw">No player here has both numbers.</Empty>
      ) : (
        <>
          <Plot
            dots={dots}
            line={line}
            x={view.x}
            y={view.y}
            find={view.q}
            faces={faces}
            before={last}
          />
          <p class="otpc-note">
            {view.all || all <= dots.length
              ? `${dots.length} players.`
              : `The ${BEST} at each position with the most ${measureOf(view.x).noun}.`}{" "}
            {all > dots.length || view.all ? (
              <button type="button" class="otpc-link" onClick={() => onPick({ all: !view.all })}>
                {view.all ? `Show the best ${BEST}` : "Show all"}
              </button>
            ) : null}
          </p>
          <Lists dots={dots} line={line} x={view.x} y={view.y} />
          <div class="otpc-row">
            {props.season > 1999 && (
              <button
                type="button"
                class="ot-btn"
                aria-pressed={view.vs}
                onClick={() => onPick({ vs: !view.vs })}
              >
                Compare with {props.season - 1}
              </button>
            )}
            <ChartShare
              data={{ dots, line, x: view.x, y: view.y }}
              season={props.season}
              scoring={props.scoring}
              per={view.per}
            />
          </div>
          {view.vs && <p class="otpc-note">Lines run from last season's dot, your players only.</p>}
        </>
      )}
    </section>
  );
}

function Choices(props: {
  readonly rows: readonly StatRowOut[];
  readonly view: View;
  readonly onPick: Change;
}): JSX.Element {
  const { rows, view, onPick } = props;
  const missing = [view.x, view.y].filter((key) => !kept(rows, key));
  return (
    <>
      <div class="ot-chips otpc-pairs" role="group" aria-label="Ready-made pairs">
        {PAIRS.map((pair) => (
          <button
            key={pair.label}
            type="button"
            disabled={!kept(rows, pair.x) || !kept(rows, pair.y)}
            aria-pressed={view.x === pair.x && view.y === pair.y}
            onClick={() => onPick({ x: pair.x, y: pair.y })}
          >
            {pair.label}
          </button>
        ))}
      </div>
      <div class="otpc-row otpc-sides">
        {(["x", "y"] as const).map((side) => (
          <label key={side} class="otps-pick">
            <span>{side === "x" ? "Across" : "Up"}</span>
            <select value={view[side]} onChange={(e) => onPick({ [side]: e.currentTarget.value })}>
              {MEASURES.map((m) => (
                <option key={m.key} value={m.key} disabled={!kept(rows, m.key)}>
                  {m.said}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      {missing.map((key) => (
        <p key={key} class="otpc-note">
          {measureOf(key).said} isn't kept for this season. Later seasons have it.
        </p>
      ))}
    </>
  );
}

function Lists(props: {
  readonly dots: readonly Dot[];
  readonly line: Line | null;
  readonly x: string;
  readonly y: string;
}): JSX.Element | null {
  const { line, x, y } = props;
  const found = ends(props.dots, line);
  if (line === null) return <p class="otpc-note">The line is drawn from 10 players up.</p>;
  const list = (title: string, dots: readonly Dot[]): JSX.Element => (
    <div>
      <h2>{title}</h2>
      <ol class="otpc-list">
        {dots.map((dot) => (
          <li key={dot.row.playerId} class="ot-taps">
            <Tap player={{ ...dot.row }} />
            <span class="otpc-words">
              <TapName player={{ ...dot.row }} beside />
              <span class="otpc-note">
                {measureOf(x).said} {amount(dot.x)}, {measureOf(y).said.toLowerCase()}{" "}
                {amount(dot.y)}. {usualWords(dot, line, y)}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
  return (
    <div class="ots-two">
      {list("Furthest above the line", found.above)}
      {list("Furthest below the line", found.below)}
    </div>
  );
}

/** My players and those I starred, at most `FACES`, by their numbers across. */
function useFaces(props: ChartProps, dots: readonly Dot[]): ReadonlySet<string> {
  const { fetch, serverUrl, token } = props.server;
  const [starred, setStarred] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    let live = true;
    void fetchTags(fetch, serverUrl, token).then((tags) => {
      if (!live || tags === null) return;
      const listed = tags.filter((t) => t.tag !== null && LIST_TAGS.includes(t.tag));
      setStarred(new Set(listed.map((t) => bareId(t.playerId))));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token]);
  return useMemo(() => {
    const mine = (d: Dot): boolean => props.whose?.(d.row) === "yours";
    const wanted = [...dots].reverse().filter((d) => mine(d) || starred.has(d.row.playerId));
    return new Set(wanted.slice(0, FACES).map((d) => d.row.playerId));
  }, [dots, starred, props.whose]);
}

/** Last season's numbers of my own players, while "Compare" is on. */
function useBefore(props: ChartProps): ReadonlyMap<string, { x: number; y: number }> {
  const { view, season, whose } = props;
  const [rows, setRows] = useState<{ season: number; rows: readonly StatRowOut[] } | null>(null);
  useEffect(() => {
    let live = true;
    if (!view.vs) return undefined;
    void props.before().then((found) => {
      if (live && found !== null) setRows({ season, rows: found });
    });
    return () => {
      live = false;
    };
  }, [view.vs, season, view.per, view.position, props.scoring]);
  return useMemo(() => {
    if (!view.vs || rows?.season !== season) return new Map();
    const mine = rows.rows.filter((row) => whose?.(row) === "yours");
    const dots = dotsOf(mine, view.x, view.y, true);
    return new Map(dots.map((d) => [d.row.playerId, { x: d.x, y: d.y }]));
  }, [view.vs, view.x, view.y, rows, season, whose]);
}
