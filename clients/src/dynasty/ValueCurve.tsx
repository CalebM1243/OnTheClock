/**
 * The dynasty list as one picture: each player's value by his place on the list, so the
 * shape of the market shows (a steep fall at the top, a long flat tail). Pointing at it,
 * or touching it, names the player at that place and what he is worth.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { DynastyValuedPlayer } from "../core/api.gen";
import { Sized } from "../stats/charts";

const HEIGHT = 180;
const PAD = { left: 40, right: 12, top: 10, bottom: 24 };

export function ValueCurve(props: {
  readonly players: readonly DynastyValuedPlayer[];
}): JSX.Element | null {
  const { players } = props;
  const shown = players.slice(0, 150);
  if (shown.length < 2) return null;
  return <Sized>{(g) => <Curve players={shown} width={g.width} />}</Sized>;
}

function Curve(props: {
  readonly players: readonly DynastyValuedPlayer[];
  readonly width: number;
}): JSX.Element {
  const { players, width } = props;
  const [at, setAt] = useState<number | null>(null);
  const top = Math.max(...players.map((p) => p.value));
  const niceTop = Math.ceil(top / 100) * 100 || 100;
  const plotW = width - PAD.left - PAD.right;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (index: number): number => PAD.left + (index / (players.length - 1)) * plotW;
  const y = (value: number): number => PAD.top + (1 - value / niceTop) * plotH;
  const line = players
    .map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`)
    .join(" ");
  const area = `${line} L${x(players.length - 1)},${y(0)} L${x(0)},${y(0)} Z`;
  const point = (event: PointerEvent): void => {
    const box = (event.currentTarget as Element).getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * width;
    const index = Math.round(((px - PAD.left) / plotW) * (players.length - 1));
    setAt(Math.min(players.length - 1, Math.max(0, index)));
  };
  const spot = at === null ? null : players[at];
  const ticksY = [0, niceTop / 2, niceTop];
  const ticksX = [1, 25, 50, 75, 100, 125, 150].filter((n) => n <= players.length);
  return (
    <div class="otdy-curve">
      <svg
        width={width}
        height={HEIGHT}
        viewBox={`0 0 ${width} ${HEIGHT}`}
        role="img"
        aria-label="Player value by place on the dynasty list"
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setAt(null)}
      >
        {ticksY.map((v) => (
          <g key={v}>
            <line
              x1={PAD.left}
              x2={width - PAD.right}
              y1={y(v)}
              y2={y(v)}
              stroke="var(--ot-grid)"
            />
            <text x={PAD.left - 8} y={y(v) + 4} text-anchor="end" class="otdy-tick">
              {v.toFixed(0)}
            </text>
          </g>
        ))}
        {ticksX.map((n) => (
          <text key={n} x={x(n - 1)} y={HEIGHT - 6} text-anchor="middle" class="otdy-tick">
            {n}
          </text>
        ))}
        <path d={area} class="otdy-area" />
        <path d={line} class="otdy-line" />
        {spot === undefined || spot === null || at === null ? null : (
          <g>
            <line x1={x(at)} x2={x(at)} y1={PAD.top} y2={y(0)} class="otdy-cross" />
            <circle cx={x(at)} cy={y(spot.value)} r={4.5} class="otdy-dot" />
          </g>
        )}
      </svg>
      {spot === undefined || spot === null || at === null ? null : (
        <div
          class="otdy-tip"
          aria-hidden="true"
          style={{
            left: `${x(at)}px`,
            transform: `translateX(${x(at) > width * 0.55 ? "calc(-100% - 12px)" : "12px"})`,
          }}
        >
          <strong>
            {spot.place}. {spot.name}
          </strong>
          <span>
            {spot.position} · {spot.team ?? "FA"}
          </span>
          <b>value {spot.value.toFixed(0)}</b>
        </div>
      )}
    </div>
  );
}
