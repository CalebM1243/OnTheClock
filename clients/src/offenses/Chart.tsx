/** The chart: a picture of the table below, so it is hidden from screen readers. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { OffenseOut } from "../core/api.gen";
import { logoUrl } from "../ui/PlayerPic";
import { HEIGHT, place, RADIUS, WIDTH } from "./place";

export function Chart(props: {
  readonly teams: readonly OffenseOut[];
  readonly recent: boolean;
  readonly chosen: string | null;
  readonly onChoose: (team: string) => void;
}): JSX.Element {
  const points = props.teams.flatMap((one) => {
    const figures = props.recent ? one.recent : one.season;
    return figures.pace === null
      ? []
      : [{ team: one.team, pace: figures.pace, passShare: figures.passShare }];
  });
  return (
    <figure class="otof-figure">
      <div class="otof-axis" aria-hidden="true">
        Passes more ↑
      </div>
      <svg class="otof-chart" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} aria-hidden="true">
        {place(points).map((spot) => (
          <g
            key={spot.team}
            class={props.chosen === spot.team ? "otof-spot otof-chosen" : "otof-spot"}
            onClick={() => props.onChoose(spot.team)}
          >
            <circle cx={spot.x} cy={spot.y} r={RADIUS} />
            <Mark team={spot.team} x={spot.x} y={spot.y} />
          </g>
        ))}
      </svg>
      <div class="otof-axis otof-right" aria-hidden="true">
        Plays faster →
      </div>
    </figure>
  );
}

/** The logo; the team's letters where there is none. */
function Mark(props: {
  readonly team: string;
  readonly x: number;
  readonly y: number;
}): JSX.Element {
  const [failed, setFailed] = useState(false);
  const src = logoUrl(props.team);
  if (src === "" || failed) {
    return (
      <text x={props.x} y={props.y + 3}>
        {props.team}
      </text>
    );
  }
  const size = 2 * RADIUS - 2;
  return (
    <image
      href={src}
      x={props.x - size / 2}
      y={props.y - size / 2}
      width={size}
      height={size}
      onError={() => setFailed(true)}
    />
  );
}
