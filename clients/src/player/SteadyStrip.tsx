/**
 * How often he has given a good week (issue #2077): one dot a game on a line of points,
 * with the middle one marked, and the counts in a sentence. It looks back only. The counting
 * is in `steady.ts`. Loaded with `import()` once his view has a game to draw.
 */
import type { JSX } from "preact";

import type { PlayerGame } from "../core/api.gen";
import { missedWords, steady, steadyPair, type Steady as Figures } from "./steady";
import { STEADY_CSS } from "./steady.styles";

type Scale = readonly [number, number];

/** Dots closer than this share of the line stand on each other. */
const NEAR = 4;

/** Where each game's dot stands: how far along the line, and how many are under it. */
export function dots(
  games: Figures["games"],
  [low, high]: Scale,
): { week: number; points: number; at: number; up: number }[] {
  const span = high - low || 1;
  const taken = new Map<number, number>();
  return [...games]
    .sort((a, b) => a.points - b.points)
    .map((game) => {
      const at = ((game.points - low) / span) * 100;
      const near = Math.round(at / NEAR);
      const up = taken.get(near) ?? 0;
      taken.set(near, up + 1);
      return { ...game, at, up };
    });
}

function Strip(props: {
  readonly figures: Figures;
  readonly scale: Scale;
  /** Whose line it is, for Compare. */
  readonly name?: string | undefined;
}): JSX.Element {
  const { figures, scale, name } = props;
  const [low, high] = scale;
  const drawn = dots(figures.games, scale);
  const tallest = Math.max(1, ...drawn.map((dot) => dot.up + 1));
  const said = figures.games.map((g) => `week ${g.week}: ${g.points.toFixed(1)}`).join(", ");
  const middle = ((figures.middle - low) / (high - low || 1)) * 100;
  return (
    <figure class="otv-steady-strip">
      {name !== undefined && <figcaption>{name}</figcaption>}
      <div
        class="otv-steady-line"
        role="img"
        aria-label={`${name ?? "His games"}: ${said}. Middle ${figures.middle.toFixed(1)}.`}
        style={{ height: `${tallest * 9 + 12}px` }}
      >
        <i class="otv-steady-middle" style={{ left: `${middle}%` }} />
        {drawn.map((dot) => (
          <i
            key={dot.week}
            class="otv-steady-dot"
            title={`Week ${dot.week}: ${dot.points.toFixed(1)}`}
            style={{ left: `${dot.at}%`, bottom: `${dot.up * 9 + 2}px` }}
          />
        ))}
      </div>
      <p class="otv-steady-ends" aria-hidden="true">
        <span>{Math.round(low)}</span>
        <span>{Math.round(high)}</span>
      </p>
    </figure>
  );
}

const scaleOf = (figures: Figures): Scale => [Math.min(0, figures.worst), figures.best];

export function Steady(props: {
  readonly games: readonly PlayerGame[];
  readonly position: string | null | undefined;
}): JSX.Element | null {
  const figures = steady(props.games, props.position);
  if (figures === null) return null;
  const words = [figures.sentence, missedWords(figures.missed)].filter(Boolean).join(" ");
  return (
    <section class="otv-steady" aria-labelledby="otv-steady-title">
      <style>{STEADY_CSS}</style>
      <h3 id="otv-steady-title">Good weeks</h3>
      <Strip figures={figures} scale={scaleOf(figures)} />
      {words !== "" && <p class="otv-steady-words">{words}</p>}
    </section>
  );
}

/** Two players' games on one scale, the same level counted for both. */
export function SteadyBoth(props: {
  readonly games: readonly [readonly PlayerGame[], readonly PlayerGame[]];
  readonly positions: readonly [string | null | undefined, string | null | undefined];
  readonly names: readonly [string, string];
}): JSX.Element | null {
  const [mine, theirs] = props.games;
  const a = steady(mine, props.positions[0]);
  const b = steady(theirs, props.positions[1]);
  if (!a || !b) return null;
  const { scale, words } = steadyPair(a, b, props.positions);
  return (
    <section class="otv-steady" aria-labelledby="otv-steady-title">
      <style>{STEADY_CSS}</style>
      <h3 id="otv-steady-title">Good weeks</h3>
      <Strip figures={a} scale={scale} name={props.names[0]} />
      <Strip figures={b} scale={scale} name={props.names[1]} />
      <p class="otv-steady-words">{words}</p>
    </section>
  );
}
